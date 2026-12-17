import hashlib
from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone
from time import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from fastapi.testclient import TestClient
from authlib.integrations.base_client.errors import OAuthError
from joserfc import jwt
from joserfc.jwk import RSAKey

from auth_fixture import TEST_AUTH
from pathodesk.api import app
from pathodesk.authentication import Authentication, COOKIE, Principal, Settings


class AuthenticationTests(unittest.TestCase):
    def test_development_override_configuration_is_fail_closed(self):
        from pathodesk.permissions import DEVELOPMENT_SUPERADMIN

        actor = UUID(int=1)
        principal = Principal(actor, "Synthetic developer", (DEVELOPMENT_SUPERADMIN,))
        with patch.dict("os.environ", {"PATHODESK_DEVELOPMENT_SUPERADMIN_ID": ""}):
            self.assertFalse(principal.has_role("Pathologist"))
        with patch.dict("os.environ", {"PATHODESK_ENVIRONMENT": "production",
                                       "PATHODESK_DEVELOPMENT_SUPERADMIN_ID": str(actor)}):
            with self.assertRaisesRegex(ValueError, "requires PATHODESK_ENVIRONMENT=development"), TestClient(app):
                pass
        with patch.dict("os.environ", {"PATHODESK_ENVIRONMENT": "development",
                                       "PATHODESK_DEVELOPMENT_SUPERADMIN_ID": str(actor),
                                       "PATHODESK_WEB_ORIGIN": "https://example.invalid"}):
            with self.assertRaisesRegex(ValueError, "requires loopback"), TestClient(app):
                pass
            self.assertFalse(Principal(UUID(int=2), "Other developer", (DEVELOPMENT_SUPERADMIN,)).has_role("Pathologist"))
            self.assertFalse(Principal(actor, "Administrator", ("Administrator",)).has_role("Pathologist"))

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
        self.auth = Authentication(Settings.from_environment(), None)
        app.state.authentication = self.auth
        self.entries = {}

        def put(kind, key, payload, _expires, *, replace=""):
            self.entries.pop((kind, replace), None)
            self.entries[kind, key] = payload

        def read(kind, key, *, consume=False):
            entry = (kind, key)
            return self.entries.pop(entry, None) if consume else self.entries.get(entry)

        def change_session(key, change):
            entry = ("session", key)
            if entry not in self.entries:
                return None
            revised = change(self.entries[entry])
            if revised is None:
                self.entries.pop(entry)
            else:
                self.entries[entry] = revised
            return revised

        self.deadline = datetime.now(timezone.utc) + timedelta(minutes=15)
        self.auth.store = Mock(put=Mock(side_effect=put), read=Mock(side_effect=read),
            session_digest=Mock(return_value=bytes(32)),
            confirm=Mock(side_effect=lambda key, **_: (self.deadline, self.deadline) if ("session", key) in self.entries else None),
            change_session=Mock(side_effect=change_session),
            revoke=Mock(side_effect=lambda key: self.entries.pop(("session", key), None)))
        self.principal = Principal(UUID(int=1), "Synthetic User", ("Pathologist",))
        self.issuer = self.auth.settings.issuer
        self.endpoints = {name: self.issuer + "/" + name for name in (
            "authorization_endpoint", "token_endpoint", "jwks_uri", "end_session_endpoint")}
        metadata = patch.object(self.auth, "metadata", return_value=self.endpoints)
        metadata.start()
        self.addCleanup(metadata.stop)

    def login(self, *, change=None, principal=True, state=None, token_error=False, step_up=False, resume_user=None):
        parameters = {"return_to": "//elsewhere", "step_up": step_up}
        if resume_user is not None:
            parameters["resume_user"] = str(resume_user)
        response = self.client.get("/api/auth/login", params=parameters,
                                   follow_redirects=False)
        query = parse_qs(urlsplit(response.headers["location"]).query)
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["prompt"], ["login"])
        if step_up:
            self.assertEqual(query["max_age"], ["0"])
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        pending = next(value for (kind, _), value in self.entries.items() if kind == 'login')
        challenge = urlsafe_b64encode(hashlib.sha256(pending["verifier"].encode()).digest()).decode().rstrip("=")
        self.assertEqual(query["code_challenge"], [challenge])
        claims = {"iss": self.issuer, "aud": [self.auth.settings.client_id], "sub": "synthetic-oidc-subject",
                  "iat": int(time()), "exp": int(time()) + 600, "nonce": query["nonce"][0], "acr": "2",
                  "auth_time": int(time())}
        claims.update(change or {})
        encoded = jwt.encode({"alg": "RS256", "kid": "oidc-test"}, claims, self.key)
        either = self.principal if principal else None
        with patch("pathodesk.authentication.httpx2.get") as get, patch(
            "pathodesk.authentication.provisioned", return_value=either
        ), patch("pathodesk.authentication.OAuth2Client.fetch_token", return_value={
            "id_token": "invalid" if token_error else encoded, "access_token": "synthetic", "expires_in": 600,
            "refresh_token": "synthetic-initial-refresh",
        }) as exchange:
            get.return_value.json.return_value = {"keys": [self.key.as_dict(private=False)]}
            response = self.client.get("/api/auth/callback", params={"code": "single-use",
                "state": state if state is not None else query["state"][0]}, follow_redirects=False)
        self.assertFalse(any(kind == 'login' for kind, _ in self.entries))
        if state is None:
            self.assertEqual(exchange.call_args.kwargs["code_verifier"], pending["verifier"])
        else:
            exchange.assert_not_called()
        return response

    def test_workspace_reauthentication_uses_neutral_return_and_binds_expected_user(self):
        response = self.login(resume_user=UUID(int=2))
        self.assertTrue(response.headers["location"].endswith("/authentication-verified?authentication=failed"))
        self.assertNotIn(COOKIE, self.client.cookies)
        response = self.login(resume_user=self.principal.id)
        self.assertTrue(response.headers["location"].endswith("/authentication-verified?resume=1"))
        self.assertIn(COOKIE, self.client.cookies)

    def test_configuration_rejects_missing_or_invalid_key_without_leaking_it(self):
        for value in ("", "not-base64", urlsafe_b64encode(bytes(31)).decode()):
            with self.subTest(value_length=len(value)), patch.dict("os.environ", {"PATHODESK_SESSION_KEY": value}):
                with self.assertRaises(ValueError):
                    Settings.from_environment()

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

    def test_poll_does_not_extend_idle_timeout_and_inactive_user_revokes(self):
        self.login()
        with patch.object(self.auth, "active", return_value=True), patch(
            "pathodesk.authentication.provisioned", return_value=self.principal
        ):
            self.assertEqual(self.client.get("/api/auth/session").status_code, 200)
            self.assertFalse(self.auth.store.confirm.call_args.kwargs["activity"])
            self.assertEqual(self.client.get("/api/specimen-names").status_code, 403)
            self.assertFalse(self.auth.store.confirm.call_args.kwargs["activity"])
            self.assertEqual(self.client.post("/api/auth/activity").status_code, 403)
            current = self.entries["session", self.client.cookies[COOKIE]]
            headers = {"origin": self.auth.settings.origin, "x-pathodesk-csrf": current["csrf"]}
            self.assertEqual(self.client.post("/api/auth/activity", headers=headers).status_code, 200)
            self.assertTrue(self.auth.store.confirm.call_args.kwargs["activity"])
        with patch.object(self.auth, "active", return_value=True), patch(
            "pathodesk.authentication.provisioned", return_value=None
        ):
            self.assertEqual(self.client.get("/api/specimen-names").status_code, 401)
            self.assertFalse(self.entries)

    def test_expired_access_token_rotates_without_fresh_mfa_or_new_cookie(self):
        self.login()
        key = self.client.cookies[COOKIE]
        payload = self.entries["session", key]
        self.assertAlmostEqual(self.auth.store.put.call_args.args[3] - time(), 12 * 3600, delta=5)
        payload["auth_time"] = 100
        payload["access_expires_at"] = time() - 1
        with patch("pathodesk.authentication.OAuth2Client.refresh_token", return_value={
            "access_token": "next-access", "refresh_token": "next-refresh", "expires_in": 90,
        }) as refresh, patch.object(self.auth, "active", return_value=True) as inspect, patch(
            "pathodesk.authentication.provisioned", return_value=self.principal,
        ):
            response = self.client.get("/api/auth/session")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("next-refresh", response.text)
            self.assertNotIn("next-access", response.text)
            self.assertEqual(self.client.cookies[COOKIE], key)
            self.assertTrue(self.client.get("/api/auth/session").is_success)
            refresh.assert_called_once_with(self.endpoints["token_endpoint"], refresh_token="synthetic-initial-refresh")
            inspect.assert_called_with("next-access", "synthetic-oidc-subject")
        self.assertEqual(self.entries["session", key]["auth_time"], 100)
        self.assertEqual(self.entries["session", key]["refresh_token"], "next-refresh")

    def test_revoked_refresh_requires_sign_in_but_provider_failure_retains_session(self):
        self.login()
        key = self.client.cookies[COOKIE]
        self.entries["session", key]["access_expires_at"] = time() - 1
        with patch("pathodesk.authentication.OAuth2Client.refresh_token",
                   side_effect=OAuthError(error="temporarily_unavailable")):
            self.assertEqual(self.client.get("/api/auth/session").status_code, 503)
        self.assertIn(("session", key), self.entries)
        with patch("pathodesk.authentication.OAuth2Client.refresh_token", side_effect=OAuthError(error="invalid_grant")):
            self.assertEqual(self.client.get("/api/auth/session").status_code, 401)
        self.assertNotIn(("session", key), self.entries)

    def test_contextual_mfa_is_bound_to_original_identity_and_keeps_session(self):
        self.login()
        key = self.client.cookies[COOKIE]
        initial = self.entries["session", key]
        initial["auth_time"] -= 500
        self.assertTrue(self.login(step_up=True, change={"sub": "different-subject"}).headers["location"]
                        .endswith("/authentication-verified?authentication=failed"))
        self.assertIs(self.entries["session", key], initial)
        self.assertTrue(self.login(step_up=True).headers["location"].endswith("/authentication-verified"))
        self.assertEqual(self.client.cookies[COOKIE], key)
        self.assertEqual(self.entries["session", key]["csrf"], initial["csrf"])
        self.assertGreater(self.entries["session", key]["auth_time"], initial["auth_time"])
