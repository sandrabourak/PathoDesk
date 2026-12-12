"""Keycloak management operations using a dedicated confidential client."""

import logging
import os
from urllib.parse import quote, urlsplit
from uuid import UUID

import httpx2

from .clinical_repository import ClinicalError

log = logging.getLogger("uvicorn.error").getChild("pathodesk.keycloak_administration")

class KeycloakAdministration:
    def __init__(self, settings):
        self.client_id = os.environ.get("PATHODESK_KEYCLOAK_ADMIN_CLIENT_ID", "")
        self.secret = os.environ.get("PATHODESK_KEYCLOAK_ADMIN_CLIENT_SECRET", "")
        if not self.client_id or not self.secret or self.client_id == settings.client_id:
            raise ClinicalError(503, "identity_administration_unavailable")
        self.issuer = settings.issuer
        parsed = urlsplit(self.issuer)
        base, _, realm = parsed.path.rpartition("/realms/")
        if not realm or "/" in realm or realm in {"master", ".", ".."}:
            raise ClinicalError(503, "identity_administration_unavailable")
        self.url = f"{parsed.scheme}://{parsed.netloc}{base}/admin/realms/{quote(realm, safe='')}"
        self.token = None

    def request(self, method, path, *, accept=(200, 201, 204), **options):
        try:
            if self.token is None:
                token = httpx2.post(
                    self.issuer + "/protocol/openid-connect/token",
                    data={"grant_type": "client_credentials"}, auth=(self.client_id, self.secret),
                    timeout=5, trust_env=False,
                )
                token.raise_for_status()
                self.token = token.json()["access_token"]
                if not isinstance(self.token, str) or not self.token:
                    raise ValueError("Invalid service token")
            response = httpx2.request(method, self.url + path, headers={"Authorization": f"Bearer {self.token}"},
                                      timeout=5, trust_env=False, **options)
            if response.status_code not in accept:
                log.warning("Keycloak account operation %s rejected with HTTP %s", method, response.status_code)
                raise ClinicalError(502, "identity_provider_failed")
            return response
        except ClinicalError:
            raise
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            log.warning("Keycloak account operation unavailable (%s)", type(error).__name__)
            raise ClinicalError(502, "identity_provider_failed") from None

    def provision(self, username, marker, profile):
        attributes = {"pathodeskInvitation": [str(marker)]}
        self.request("POST", "/users", accept=(201, 409), json={
            **profile, "username": username, "enabled": False, "attributes": attributes,
            "requiredActions": ["CONFIGURE_TOTP"],
        })
        records = self.request("GET", "/users", params={"username": username, "exact": "true", "max": 2}).json()
        if len(records) != 1 or records[0].get("username") != username:
            raise ClinicalError(409, "provider_account_conflict")
        subject = str(UUID(records[0]["id"]))
        account = self.request("GET", self.account_path(subject)).json()
        if account.get("attributes", {}).get("pathodeskInvitation") != attributes["pathodeskInvitation"]:
            raise ClinicalError(409, "provider_account_conflict")
        return subject

    def account_path(self, subject):
        try:
            return f"/users/{UUID(subject)}"
        except (ValueError, TypeError, AttributeError):
            raise ClinicalError(409, "unsupported_provider_identity") from None

    def require_managed(self, subject, user_id):
        account = self.request("GET", self.account_path(subject)).json()
        if account.get("attributes", {}).get("pathodeskInvitation") != [str(user_id)]:
            raise ClinicalError(409, "provider_account_not_managed")

    def update(self, subject, **fields):
        self.request("PUT", self.account_path(subject), json=fields)

    def revoke(self, subject):
        self.request("POST", self.account_path(subject) + "/logout")

    def remove_otp(self, subject):
        account_path = self.account_path(subject)
        current = self.request("GET", account_path).json()
        actions = sorted(set(current.get("requiredActions") or []) | {"CONFIGURE_TOTP"})
        self.update(subject, requiredActions=actions)
        path = account_path + "/credentials"
        for credential in self.request("GET", path).json():
            if credential["type"] == "otp":
                identifier = quote(credential["id"], safe="")
                if identifier in {"", ".", ".."}:
                    raise ClinicalError(502, "identity_provider_failed")
                self.request("DELETE", path + "/" + identifier, accept=(204, 404))

    def password(self, subject, password):
        self.request("PUT", self.account_path(subject) + "/reset-password",
                     json={"type": "password", "value": password, "temporary": False})
