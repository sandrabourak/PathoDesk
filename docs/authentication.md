# Phase 9.1 local identity setup

## Windows credential configuration

After provisioning the realm and session key, run the [one-time Windows configuration](gui.md#one-time-setup). It stores administrative client credentials only when a client ID is configured and uses the existing Keycloak account, TOTP and browser session workflows. DPAPI files are tied to the current Windows user. Use the hidden prompts again after moving to another account or machine. The separate demo launcher ignores regular saved configuration. For demo, explicitly supply its session key to the process or provision a separate protected `demo-session-key.dpapi` using the session-key procedure below.

Use an existing supported local Keycloak installation where available. Keep Keycloak, PostgreSQL, Vite and FastAPI bound to loopback, and use only synthetic PathoDesk records. Outside local development the configured issuer and browser origin must use HTTPS. The first release is scoped to explicitly provisioned synthetic users. See [clinical access](clinical-access.md) for role-specific actions and local case assignment. Production access and multi-laboratory deployment remain deferred.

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
4. In **Realm settings → Sessions** set **SSO Session Max** to 12 hours and **SSO Session Idle** to at least 30 minutes. Confirm any **Client Session Max** and **Client Session Idle** overrides for `pathodesk-web` support those values. In **Realm settings → Tokens**, choose a shorter **Access Token Lifespan**, such as five minutes. Enable **Revoke Refresh Token** and use **Refresh Token Max Reuse** of 0. Keep standard online refresh tokens. PathoDesk handles rotation on the server and applies its own inactivity lock even if Keycloak's idle limits are longer. [Keycloak session and token settings](https://www.keycloak.org/docs/26.8.0/server_admin/#_timeouts)
5. Follow [Deploy the PathoDesk login theme](#deploy-the-pathodesk-login-theme) and select the PathoDesk login theme for the realm.

[Keycloak step-up authentication setup](https://www.keycloak.org/docs/latest/server_admin/index.html#creating-a-browser-login-flow-with-step-up-mechanism) and [Keycloak theme customization](https://www.keycloak.org/ui-customization/themes) describe the realm controls and authentication flow definitions.

## Deploy the PathoDesk login theme

Use the [normal local updater](gui.md#update-and-restart) to synchronize the configured installation. For theme-only deployment, verify the installation path serving the configured issuer and pass that path from the project root. The following is the standard local checkout location.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\Build-KeycloakTheme.ps1 -InstallDirectory .\local-data\keycloak-26.8.2\keycloak-26.8.2
```

The script validates the installation, synchronizes managed files by hash and removes the obsolete logo from the generated and deployed theme. The build-only form, without `-InstallDirectory`, prints the generated theme path for isolated verification. For initial setup select **Login theme → pathodesk** in the realm's **Themes** settings. After deployment, open login and logout confirmation in a fresh browser session. If Keycloak still serves an old template, restart only the configured Keycloak instance with its existing startup configuration after coordinating any active work, then verify both pages again.

The theme inherits the Keycloak forms for credentials, password updates, authenticator enrollment and verification. Its footer, messages and stylesheet supply the PathoDesk branding, and a small presentation script arranges supporting text and labels. Keycloak continues to handle credentials, form validation, security tokens and authentication actions. The React sign-in gate and the light Keycloak pages use the same outlined light SVG. During the PD migration, the regular provider served the legacy image because its deployed footer and assets were stale. Synchronizing the installed files fixed both public login and logout confirmation without a restart.

Verification screenshots are stored locally under `local-data/authentication-screenshots/`. Keep account names, passwords, OTP codes and enrollment secrets out of screenshot captures.

## Provision the first two PathoDesk users

In the dedicated realm create separate human identities for the owner as Development Superadmin and for everyday work as Pathologist. Use temporary passwords delivered privately and require password update and OTP enrollment on first login. Obtain the immutable subject of each user from the realm administrator console (Keycloak user ID for the default public subject mapper), and use the exact realm issuer from discovery. Never map an account by username or email alone. Keep identifiers and account information out of source, especially provider credentials and TOTP recovery material.

Stop the existing application launcher, then use the migration owner and the [administrative migration procedure](database-migrations.md#initialize-and-upgrade) to upgrade to `0009_account_credential_state` (which includes `0003_user_identity`). In pgAdmin connected to the dedicated local development database as `pathodesk_migrator`, execute this transaction after replacing the local placeholders. Use distinct accounts and exact IDs. An existing row with a conflicting username or identity causes rollback. Existing historical users keep their UUIDs and remain unavailable for sign-in unless explicitly provisioned.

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

Use [Phase 9.3 account recovery](administration.md#invitation-activation-and-recovery) for mapped accounts after the dedicated provider client is configured. For initial setup or owner-managed Development Superadmin recovery, verify the person's identity through the designated realm administrator, revoke affected Keycloak sessions, and require a password update or new OTP enrollment as appropriate.

## Verification and limits

For the owner's local setup, verify first login and TOTP enrollment with both users, successful subsequent TOTP challenges, rejection of a wrong password and OTP, rejection of an unmapped account, revocation after deactivation, logout, and expiry followed by same-user draft recovery. Check that opening another account drops the prior workspace. Verify attributed registration and editing lease ownership on the actual PostgreSQL application. Confirm the login, TOTP and recovery screens render the inherited forms and the approved local branding.

The browser receives an opaque Secure, HttpOnly cookie and a CSRF value kept in memory. PostgreSQL shares session and pending-login state across workers. The server encrypts access tokens, refresh tokens, PKCE state and other private fields using AES-256-GCM. It binds each ciphertext to the issuer, client, origin, record kind and cookie digest. A PostgreSQL row lock serializes renewal for the same cookie. The winning worker commits the rotated credentials before other workers can use them. Workers still introspect the access token and check the mapped user's current generation, roles and permissions on protected requests. Renewing a provider token never changes the signed MFA authentication time or either PathoDesk deadline. PostgreSQL expires and revokes sessions independently of provider token lifetimes.

| Backend environment variable | Default | Range |
| --- | --- | --- |
| `PATHODESK_SESSION_MAX_HOURS` | 12 | 1–24 hours |
| `PATHODESK_SESSION_IDLE_MINUTES` | 15 | 1–60 minutes |

Use the same settings on all workers and restart the backend after changes. The absolute limit is fixed when signing in. The shorter applicable Keycloak session policy can end access earlier. Existing sessions from before this upgrade keep their original deadlines and need one new sign-in to obtain refresh tokens.

Foreground typing, pointer and touch actions, scrolling with the wheel and keyboard interactions report activity through the CSRF-protected `POST /api/auth/activity` endpoint. Clinical clients can use the same endpoint after genuine user interactions. Session status checks and editing lease heartbeats leave the inactivity deadline unchanged. A reader who stays on a static page can choose **Stay signed in** when warned. PathoDesk warns about both deadlines and keeps same-user unsaved work in the tab through a lock or connectivity failure.

Sensitive account and demo operations can request a fresh Keycloak verification. The prompt opens from the action that needs it and verifies the same account. Closing that tab returns to the pending form. Routine clinical activity and ordinary account spelling or title corrections use the existing session.

Temporary clinical data is available only through the dedicated `-Temporary` launcher. It uses one worker and a PostgreSQL session lock to prevent a second worker from serving a conflicting in-memory workspace. Losing that lock makes the workspace unavailable. A workspace's backend restart discards its temporary clinical records. Authentication sessions remain independent of those records. Use a separate browser profile if you need to run both origins concurrently on the same host, because cookies are shared across ports. The regular multi-worker launcher serves the persistent workflow.

## Upgrade and configure the local session key

1. Stop PathoDesk. As the migration owner, run `python -m alembic upgrade head`, confirm `0009_account_credential_state` is the current revision, then reapply the [restricted application grants](database-migrations.md#role-provisioning). Renewal uses the existing encrypted session table and requires the restricted ciphertext update grant. Keep previously mapped accounts. Apply the provisioning transaction above only for accounts that have yet to be linked.
2. On Windows, create the per-user DPAPI-encrypted key once using the following PowerShell commands. Run the launcher under the same Windows account. The file is outside the repository. Keep its directory private and keep the encryption key separate from database backups.

   ```powershell
   $sessionKeyFile = Join-Path $env:LOCALAPPDATA 'PathoDesk\session-key.dpapi'
   if (Test-Path -LiteralPath $sessionKeyFile) { throw 'The session key already exists.' }
   New-Item -ItemType Directory -Force (Split-Path $sessionKeyFile) | Out-Null
   $sessionKeyBytes = New-Object byte[] 32
   $sessionRng = [Security.Cryptography.RandomNumberGenerator]::Create()
   try {
       $sessionRng.GetBytes($sessionKeyBytes)
       $sessionSecureKey = ConvertTo-SecureString ([Convert]::ToBase64String($sessionKeyBytes)) -AsPlainText -Force
       try { $sessionSecureKey | ConvertFrom-SecureString | Set-Content -LiteralPath $sessionKeyFile }
       finally { $sessionSecureKey.Dispose() }
   } finally {
       [Array]::Clear($sessionKeyBytes, 0, $sessionKeyBytes.Length)
       $sessionRng.Dispose()
   }
   ```

3. Start Keycloak and run the [Windows launcher](gui.md#everyday-postgresql-startup). It defaults to two persistent API workers. Sign in with each provisioned account and confirm the displayed identity. In a synthetic draft, save and reopen the report, restart the backend while the session is still valid, and verify continued access. Sign out and confirm the protected workspace is unavailable until sign-in.
4. For a managed launch, inject the same Base64-encoded random 32-byte value as `PATHODESK_SESSION_KEY` into every worker through a secret manager. An environment value overrides the Windows key file. For key replacement, stop every worker and have the migration owner delete rows from `browser_auth_state` before restarting with a new shared key. This revokes all browser sessions and pending logins without touching user mappings or clinical records. Do not mix keys while rolling out a replacement. Exclude the authentication table data from clinical backups where possible. After restoring a backup, clear that table before serving requests to prevent old sessions from becoming active again.

### Verification on 11 December 2026

- A disposable Keycloak 26.8.2 realm and PostgreSQL 19.0 cluster ran only on IPv4 loopback. Edge loaded the branded login artwork and completed the first TOTP enrollment, rejection of an incorrect password and OTP, a new TOTP sign-in, authenticated PostgreSQL patient registration, and logout. The browser received the opaque Secure and HttpOnly cookie. Direct protected requests were refused after logout.
- The complete backend suite passed 129 tests with no skips on the isolated cluster. This included identity migration, restricted grants, account deactivation and editing-lease attribution, as well as native PostgreSQL backup and recovery. No disposable schema remained.
- The standard browser suite passed 118 tests. The persistent browser test passed separately using live PostgreSQL, and the workspace lock and same-user recovery regression passed separately. The TypeScript check, production build and diff whitespace check passed.
- The owner's regular PostgreSQL database and accounts were left untouched. Follow the provisioning procedure above, then use the Windows launcher to test both daily accounts. Provider-side password recovery remains an administrator procedure.

### Shared-session completion verification

- Edge verified a real Keycloak login with the authorization request and callback handled by separate API workers. The browser retained its original session after both workers restarted. Both workers rejected the session after logout and after the mapped account was deactivated. The dedicated temporary API lost its synthetic patient record on restart while the authentication session remained valid.
- All 131 backend tests passed on disposable PostgreSQL with restricted application and maintenance roles. Coverage includes atomic single-use login state, concurrent renewal and revocation, expired-row cleanup, encryption-key and origin isolation, editing-lease attribution, and exclusive ownership and restart behavior of the temporary workspace. Zero disposable schemas remained.

### Token renewal verification

- Disposable Keycloak with six-second access tokens and single-use refresh tokens passed three renewal cycles shared by two backend workers. The browser cookie and absolute deadline stayed fixed. Polling left the idle deadline unchanged, genuine activity extended it, and contextual MFA kept the original browser session. Deactivation and logout revoked access.
- The full disposable PostgreSQL suite passed 139 tests. The standard browser suite passed 126 tests, with its PostgreSQL-dependent test run separately against the live database. TypeScript, the production build and Git whitespace checks passed.

### Workspace continuity

The browser retries transient verification failures automatically while the previous workspace is locked. The same account resumes its existing working copy and selected specimen. Updated permissions restrict the corresponding features without remounting an otherwise authorized report editor. An explicit sign-out notifies other tabs to lock and verify their sessions. The notification carries no identity or clinical data. Periodic status checks still verify the provider and current permissions. They leave the inactivity deadline unchanged.
- The regular Playwright suite passed 119 tests. Its PostgreSQL-dependent test passed in a separate live run. TypeScript, the Vite production build, Windows DPAPI key round-trip and Git whitespace checks passed.

The synthetic FHIR document service takes the established authenticated browser principal, including its opaque session lookup digest. It rechecks current expiry, revocation and account generation at the export transaction's final authorization decision. [Export security contract](fhir-r4-export.md)

The [synthetic FHIR API](fhir-r4-api.md) uses separate Keycloak machine clients and local integration grants. Browser authentication binds the account, generation and opaque session lookup to the authenticated request for human document export.

The Phase 12.4 corrective suite verifies two isolated Keycloak service-account subjects and separate PathoDesk grants. Provider introspection precedes the final PostgreSQL scope decision. [Synthetic exchange verification](fhir-r4-api.md#verification)
