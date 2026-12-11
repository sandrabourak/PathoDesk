# Phase 9.1 local identity setup

Use an existing supported local Keycloak installation where available. Keep Keycloak, PostgreSQL, Vite and FastAPI bound to loopback, and use only synthetic PathoDesk records. Outside local development the configured issuer and browser origin must use HTTPS. The first release is scoped to explicitly provisioned synthetic users. It does not enforce production case assignment, role-specific actions or laboratory tenancy.

## Start Keycloak locally

Reuse an existing supported installation or obtain the official Windows ZIP for Keycloak 26.8.2. Use a supported JVM such as OpenJDK 25. From the extracted Keycloak directory, start the dedicated development server on loopback. Use the local administration console to create the initial administrator if prompted.

```powershell
.\bin\kc.bat start-dev --http-host=127.0.0.1 --http-port=8080
```

[Keycloak downloads](https://www.keycloak.org/downloads) and [supported runtime configurations](https://www.keycloak.org/server/supported-configurations).

## Configure the Keycloak realm

1. Create a dedicated local realm, for example `pathodesk`, with self-registration off. Set the display name to PathoDesk. In the daily development realm, leave email-based recovery off until a trusted mail setup and recovery process are approved. Administer the realm through its separate administrator account.
2. Create an OpenID Connect client `pathodesk-web` with confidential client authentication, Standard flow enabled and PKCE method S256 required. Disable Direct access grants, Implicit flow and service accounts. Set the exact valid redirect URI to `http://127.0.0.1:5173/api/auth/callback` and the exact valid post-logout redirect URI to `http://127.0.0.1:5173/`. Add an additional pair only if you use another local Vite port. No wildcard origins or redirects are required. On the dedicated client scope, add an **Audience** mapper that includes `pathodesk-web` in access tokens and token introspection. Leave it out of ID tokens. Keycloak uses that audience to authorize token introspection.
3. Create and bind a dedicated **Browser flow** for this client using Keycloak's step-up flow example. Keep the default `acr` client scope and map ACR `2` to LoA 2. In the authentication branch, add two ordered conditional subflows. LoA 1 uses the required **Username Password Form**. LoA 2 uses the required **OTP Form** with the LoA condition's **Max Age** set to `0`. Set the OTP policy to time based, HMAC-SHA1, six digits and a 30-second period. Enable the **Configure OTP** required action. Keep alternate identity providers and credential bypasses out of this development flow. Verify that a signed ID token contains `acr=2` only after successful MFA. PathoDesk requests essential ACR 2 and rejects lesser or missing assertions.
4. Choose local realm session and access-token lifespans deliberately. PathoDesk requires an active provider token at every protected request. Its session ends after 15 minutes without clinical activity, one hour at most, or when the provider token expires, whichever is first. The backend does not refresh tokens silently.
5. Run `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Build-KeycloakTheme.ps1`. Copy the printed `pathodesk` theme directory into the local Keycloak installation's `themes` directory. Select the PathoDesk Login theme for the realm. The theme inherits the provider forms, including OTP enrollment and challenge, and uses the existing approved PathoDesk wordmark and locally hosted font.

[Keycloak step-up authentication setup](https://www.keycloak.org/docs/latest/server_admin/index.html#creating-a-browser-login-flow-with-step-up-mechanism) and [Keycloak theme customization](https://www.keycloak.org/ui-customization/themes) describe the realm controls and authentication flow definitions.

## Provision the first two PathoDesk users

In the dedicated realm create separate human identities for the owner as Development Superadmin and for everyday work as Pathologist. Use temporary passwords delivered privately and require password update and OTP enrollment on first login. Obtain the immutable subject of each user from the realm administrator console (Keycloak user ID for the default public subject mapper), and use the exact realm issuer from discovery. Never map an account by username or email alone. Keep identifiers and account information out of source, especially provider credentials and TOTP recovery material.

Stop the existing application launcher, then use the migration owner and the [administrative migration procedure](database-migrations.md#initialize-and-upgrade) to apply `0003_user_identity`. In pgAdmin connected to the dedicated local development database as `pathodesk_migrator`, execute this transaction after replacing the local placeholders. Use distinct accounts and exact IDs. An existing row with a conflicting username or identity causes rollback. Existing historical users keep their UUIDs and remain unavailable for sign-in unless explicitly provisioned.

```sql
BEGIN;
INSERT INTO pathodesk.roles (id, name, is_active)
SELECT gen_random_uuid(), name, true
FROM (VALUES ('Development Superadmin'), ('Administrator'), ('Accessioning Staff'),
             ('Pathologist'), ('External Clinician')) AS approved(name)
ON CONFLICT (name) DO NOTHING;

WITH provisioned AS (
    INSERT INTO pathodesk.users
        (id, username, first_name, last_name, is_active, oidc_issuer, oidc_subject, synthetic_access)
    VALUES
        (gen_random_uuid(), 'local-owner-admin', 'Local', 'Development Admin', true,
         '<exact-realm-issuer>', '<development-superadmin-subject>', true),
        (gen_random_uuid(), 'local-owner-pathologist', 'Local', 'Pathologist', true,
         '<exact-realm-issuer>', '<pathologist-subject>', true)
    RETURNING id, username
)
INSERT INTO pathodesk.user_roles (user_id, role_id)
SELECT provisioned.id, roles.id
FROM provisioned JOIN pathodesk.roles AS roles
  ON roles.name = CASE provisioned.username
    WHEN 'local-owner-admin' THEN 'Development Superadmin' ELSE 'Pathologist' END;
COMMIT;
```

For password recovery without mail, verify the person's identity through the local administrator, reset a temporary password privately, require password update, and revoke affected Keycloak sessions. Reset OTP only after verifying ownership, then require Configure OTP again. Deactivate the matching PathoDesk user to suspend application access immediately. Application and provider deactivation are checked independently.

## Verification and limits

For the owner's local setup, verify first login and TOTP enrollment with both users, successful subsequent TOTP challenges, rejection of a wrong password and OTP, rejection of an unmapped account, revocation after deactivation, logout, and expiry followed by same-user draft recovery. Check that opening another account drops the prior workspace. Verify attributed registration and editing lease ownership on the actual PostgreSQL application. Confirm the login, TOTP and recovery screens render the inherited forms and the approved local branding.

The browser receives only an opaque Secure, HttpOnly cookie and a CSRF value kept in memory. Provider tokens remain with the backend. The local launcher runs one backend worker. Restart invalidates browser sessions and temporary records. A multi-worker deployment will require a shared session design. No production authorization, invitations or administrative console are enabled here.

### Verification on 11 December 2026

- A disposable Keycloak 26.8.2 realm and PostgreSQL 19.0 cluster ran only on IPv4 loopback. Edge loaded the branded login artwork and completed the first TOTP enrollment, rejection of an incorrect password and OTP, a new TOTP sign-in, authenticated PostgreSQL patient registration, and logout. The browser received the opaque Secure and HttpOnly cookie. Direct protected requests were refused after logout.
- The complete backend suite passed 129 tests with no skips on the isolated cluster. This included identity migration, restricted grants, account deactivation and editing-lease attribution, as well as native PostgreSQL backup and recovery. No disposable schema remained.
- The standard browser suite passed 118 tests. The persistent browser test passed separately using live PostgreSQL, and the workspace lock and same-user recovery regression passed separately. The TypeScript check, production build and diff whitespace check passed.
- The owner's regular PostgreSQL database and accounts were left untouched. Follow the provisioning procedure above, then use the Windows launcher to test both daily accounts. Provider-side password recovery remains an administrator procedure.
