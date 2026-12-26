# Local Authentication and Authorization

HealthReach AI uses a local, provider-independent password authentication
implementation backed by SQLite.

## Identity and authorization

- Passwords are hashed with Argon2id.
- Sessions are stored server-side in SQLite.
- Session cookies contain cryptographically random opaque identifiers.
- Only SHA-256 hashes of session and CSRF identifiers are stored in SQLite.
- Agent sessions are persistent and bound to user and organization identifiers.
- Authorization uses explicit roles and permissions.

Roles:

- `platform_admin`
- `organization_admin`
- `health_analyst`
- `viewer`

Organization memberships and study-area grants are enforced for API and agent
access. Platform administrators may manage platform configuration and access
registered study areas.

## Session security

- Session cookies use `HttpOnly`, `Secure` in production, `Lax` SameSite, and
  explicit paths and lifetimes.
- Authentication rotates the opaque session identifier.
- Sessions expire by absolute and idle timeout.
- Logout deletes the server-side session and both cookies.
- State-changing API operations require a matching CSRF token.
- Browser mutations validate `Origin` or `Referer`.
- WebSocket connections validate origin and require an authenticated principal.

## First administrator provisioning

Public registration is disabled. Provision the first administrator locally:

```powershell
$env:AUTH_BOOTSTRAP_TOKEN = "<high-entropy bootstrap secret>"
.\.venv\Scripts\python.exe scripts\provision_first_administrator.py
Remove-Variable AUTH_BOOTSTRAP_TOKEN
```

The bootstrap token is a deployment secret and must never be committed. The
provisioning script creates no hardcoded administrator credentials.

A bootstrap API is also available at `POST /api/auth/bootstrap`, but it is only
accepted when no users exist and the configured bootstrap token is valid.

## Persistent storage

The default authentication database is:

```text
data/metadata/auth.sqlite3
```

It contains organizations, users, memberships, study-area grants, sessions,
agent sessions, and login-attempt rate-limit state. Application scientific,
raw, and processed datasets are not moved or modified.

## Production requirements

Before production deployment:

1. Set `APP_ENVIRONMENT=production`.
2. Set a persistent, backed-up `AUTH_DATABASE_PATH`.
3. Use HTTPS and set `AUTH_ALLOWED_ORIGINS`.
4. Use a secret bootstrap token only during provisioning.
5. Use a reverse proxy or platform session controls appropriate to deployment.
6. Protect the authentication database with operating-system permissions.
7. Configure backup and restore procedures for the SQLite database.

Local development authentication is password-based and uses the same secure
session implementation. It does not contain a hidden authentication bypass.
