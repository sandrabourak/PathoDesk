import hashlib
from base64 import urlsafe_b64encode
from time import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import RSAKey

from auth_fixture import TEST_AUTH
from pathodesk.api import app
from pathodesk.authentication import COOKIE, Principal


class AuthenticationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = RSAKey.generate_key(2048, parameters={"kid": "oidc-test"}, private=True)

    def setUp(self):
        env = patch.dict("os.environ", TEST_AUTH)
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app, base_url="https://127.0.0.1:15173")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.auth = app.state.authentication
        self.principal = Principal(UUID(int=1), "Synthetic User", ("Pathologist",))
        self.issuer = self.auth.settings.issuer
        self.endpoints = {name: self.issuer + "/" + name for name in (
            "authorization_endpoint", "token_endpoint", "jwks_uri", "end_session_endpoint")}
        metadata = patch.object(self.auth, "metadata", return_value=self.endpoints)
        metadata.start()
        self.addCleanup(metadata.stop)

    def login(self, *, change=None, principal=True, state=None, token_error=False):
        response = self.client.get("/api/auth/login", params={"return_to": "//elsewhere"}, follow_redirects=False)
        query = parse_qs(urlsplit(response.headers["location"]).query)
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["prompt"], ["login"])
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        pending = next(iter(self.auth.pending.values()))
        challenge = urlsafe_b64encode(hashlib.sha256(pending.verifier.encode()).digest()).decode().rstrip("=")
        self.assertEqual(query["code_challenge"], [challenge])
        claims = {"iss": self.issuer, "aud": [self.auth.settings.client_id], "sub": "synthetic-oidc-subject",
                  "iat": int(time()), "exp": int(time()) + 600, "nonce": query["nonce"][0], "acr": "2"}
        claims.update(change or {})
        encoded = jwt.encode({"alg": "RS256", "kid": "oidc-test"}, claims, self.key)
        either = self.principal if principal else None
        with patch("pathodesk.authentication.httpx2.get") as get, patch(
            "pathodesk.authentication.provisioned", return_value=either
        ), patch("pathodesk.authentication.OAuth2Client.fetch_token", return_value={
            "id_token": "invalid" if token_error else encoded, "access_token": "synthetic", "expires_in": 600
        }) as exchange:
            get.return_value.json.return_value = {"keys": [self.key.as_dict(private=False)]}
            response = self.client.get("/api/auth/callback", params={"code": "single-use",
                "state": state if state is not None else query["state"][0]}, follow_redirects=False)
        self.assertFalse(self.auth.pending)
        if state is None:
            self.assertEqual(exchange.call_args.kwargs["code_verifier"], pending.verifier)
        else:
            exchange.assert_not_called()
        return response

    def test_login_session_csrf_logout_and_direct_api(self):
        for path in ("/api/specimen-names", "/api/persistent/organizations", "/api/auth/session"):
            self.assertEqual(self.client.get(path).status_code, 401, path)
        response = self.login()
        self.assertEqual(response.headers["location"], self.auth.settings.origin + "/")
        self.assertIn("Secure", response.headers["set-cookie"])
        self.assertIn(COOKIE, self.client.cookies)
        with patch.object(self.auth, "active", return_value=True), patch(
            "pathodesk.authentication.provisioned", return_value=self.principal
        ):
            session = self.client.get("/api/auth/session").json()
            self.assertEqual(session["id"], str(self.principal.id))
            self.assertEqual(self.client.post("/api/auth/logout").status_code, 403)
            headers = {"origin": self.auth.settings.origin, "x-pathodesk-csrf": session["csrf"]}
            self.assertEqual(self.client.get("/api/specimen-names", headers={"x-pathodesk-user": str(UUID(int=2))}).status_code, 401)
            self.assertEqual(self.client.get("/api/specimen-names").headers["cache-control"], "no-store")
            self.assertEqual(self.client.post("/api/auth/logout", headers=headers).status_code, 200)
            self.assertEqual(self.client.get("/api/specimen-names").status_code, 401)

    def test_rejects_bad_provider_assertions_and_unprovisioned_user(self):
        for options in ({"state": "wrong"}, {"token_error": True}, {"principal": False},
                        {"change": {"acr": "1"}}, {"change": {"nonce": "wrong"}},
                        {"change": {"iss": "https://wrong.invalid/realm"}}, {"change": {"aud": "wrong"}}):
            with self.subTest(options=options):
                self.assertTrue(self.login(**options).headers["location"].endswith("/?authentication=failed"))
                self.assertNotIn(COOKIE, self.client.cookies)

    def test_expiry_revocation_and_temporary_isolation(self):
        self.login()
        session = next(iter(self.auth.sessions.values()))
        original_deadline = session.idle_until
        with patch.object(self.auth, "active", return_value=True), patch(
            "pathodesk.authentication.provisioned", return_value=self.principal
        ):
            self.assertEqual(self.client.get("/api/auth/session").status_code, 200)
            self.assertEqual(session.idle_until, original_deadline)
            session.idle_until = time() - 1
            self.assertEqual(self.client.get("/api/specimen-names").status_code, 401)
        self.login()
        with patch.object(self.auth, "active", return_value=True), patch(
            "pathodesk.authentication.provisioned", return_value=None
        ):
            self.assertEqual(self.client.get("/api/specimen-names").status_code, 401)
            self.assertFalse(self.auth.sessions)
        other = Principal(UUID(int=2), "Other", ("Pathologist",))
        self.assertIsNot(self.auth.repository(self.principal), self.auth.repository(other))
        self.assertIs(self.auth.repository(self.principal), self.auth.repository(self.principal))
