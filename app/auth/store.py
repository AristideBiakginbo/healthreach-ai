"""SQLite persistence for users, memberships, sessions, and agent sessions."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from pydantic import BaseModel, ConfigDict

from app.auth.models import Principal, Role
from app.config import get_settings

_PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)
_LOCK = threading.RLock()


class UserRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: str
    email: str
    display_name: str
    organization_id: str
    organization_name: str
    role: Role
    active: bool
    password_change_required: bool


class AuthStoreUnavailable(RuntimeError):
    pass


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def secure_token() -> str:
    return secrets.token_urlsafe(32)


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def database_path() -> Path:
    settings = get_settings()
    configured = settings.auth_database_path
    path = Path(configured)
    if not path.is_absolute():
        path = Path(__file__).resolve().parents[2] / path
    return path


def connect() -> sqlite3.Connection:
    path = database_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection
    except (OSError, sqlite3.Error) as error:
        raise AuthStoreUnavailable("Authentication persistence is unavailable.") from error


def initialize_auth_store() -> None:
    schema = """
    CREATE TABLE IF NOT EXISTS organizations (
        organization_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        slug TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        email TEXT NOT NULL UNIQUE,
        display_name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1,
        password_change_required INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS organization_memberships (
        user_id TEXT NOT NULL,
        organization_id TEXT NOT NULL,
        role TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (user_id, organization_id),
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
        FOREIGN KEY (organization_id) REFERENCES organizations(organization_id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS study_area_access (
        organization_id TEXT NOT NULL,
        study_area_id TEXT NOT NULL,
        granted_at TEXT NOT NULL,
        PRIMARY KEY (organization_id, study_area_id),
        FOREIGN KEY (organization_id) REFERENCES organizations(organization_id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS sessions (
        session_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        organization_id TEXT NOT NULL,
        csrf_hash TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        idle_expires_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
        FOREIGN KEY (organization_id) REFERENCES organizations(organization_id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS agent_sessions (
        agent_session_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        organization_id TEXT NOT NULL,
        payload TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
        FOREIGN KEY (organization_id) REFERENCES organizations(organization_id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS login_attempts (
        attempt_id TEXT PRIMARY KEY,
        email TEXT NOT NULL,
        ip_address TEXT NOT NULL,
        attempted_at TEXT NOT NULL,
        succeeded INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS login_attempt_lookup
        ON login_attempts(email, ip_address, attempted_at);
    """
    with _LOCK:
        try:
            with connect() as connection:
                connection.executescript(schema)
        except sqlite3.Error as error:
            raise AuthStoreUnavailable("Authentication persistence is unavailable.") from error


def hash_password(password: str) -> str:
    return _PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        _PASSWORD_HASHER.verify(password_hash, password)
        return True
    except VerifyMismatchError:
        return False


def count_users() -> int:
    with _LOCK:
        with connect() as connection:
            row = connection.execute("SELECT COUNT(*) AS count FROM users").fetchone()
            return int(row["count"] if row is not None else 0)


def get_first_user() -> UserRecord:
    with _LOCK:
        with connect() as connection:
            row = connection.execute(
                "SELECT user_id FROM users WHERE active=1 ORDER BY created_at LIMIT 1"
            ).fetchone()
    if row is None:
        raise LookupError("No provisioned authentication user.")
    return get_user_by_id(row["user_id"])


def create_organization_user(
    *,
    principal: Principal,
    email: str,
    display_name: str,
    password: str,
    role: Role,
) -> UserRecord:
    if principal.role not in (Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN):
        raise PermissionError("User provisioning is restricted.")
    if role == Role.PLATFORM_ADMIN and principal.role != Role.PLATFORM_ADMIN:
        raise PermissionError("Only a platform administrator can create platform administrators.")
    now = _now()
    user_id = "usr-" + secrets.token_hex(12)
    with _LOCK:
        with connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO users(
                        user_id,email,display_name,password_hash,active,
                        password_change_required,created_at,updated_at
                    ) VALUES(?,?,?,?,?,?,?,?)
                    """,
                    (
                        user_id,
                        email.strip().lower(),
                        display_name.strip(),
                        hash_password(password),
                        1,
                        1,
                        _iso(now),
                        _iso(now),
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO organization_memberships(
                        user_id,organization_id,role,created_at
                    ) VALUES(?,?,?,?)
                    """,
                    (user_id, principal.organization_id, role.value, _iso(now)),
                )
            except sqlite3.IntegrityError as error:
                raise ValueError("A user with that email already exists.") from error
    return get_user_by_id(user_id)


def list_organization_users(principal: Principal) -> tuple[UserRecord, ...]:
    if principal.role not in (Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN):
        raise PermissionError("User listing is restricted.")
    with _LOCK:
        with connect() as connection:
            rows = connection.execute(
                """
                SELECT u.user_id FROM users u
                JOIN organization_memberships m ON m.user_id=u.user_id
                WHERE m.organization_id=? AND u.active=1
                ORDER BY u.email
                """,
                (principal.organization_id,),
            ).fetchall()
    return tuple(get_user_by_id(row["user_id"]) for row in rows)


def change_password(user_id: str, password: str) -> None:
    now = _now()
    with _LOCK:
        with connect() as connection:
            cursor = connection.execute(
                """
                UPDATE users
                SET password_hash=?,password_change_required=0,updated_at=?
                WHERE user_id=? AND active=1
                """,
                (hash_password(password), _iso(now), user_id),
            )
    if cursor.rowcount != 1:
        raise LookupError("Unknown active user.")


def provision_first_administrator(
    *,
    email: str,
    display_name: str,
    password: str,
    organization_name: str = "Local Organization",
) -> UserRecord:
    if count_users() != 0:
        raise ValueError("An authentication identity has already been provisioned.")
    now = _now()
    organization_id = "org-" + secrets.token_hex(12)
    user_id = "usr-" + secrets.token_hex(12)
    slug = "local"
    with _LOCK:
        with connect() as connection:
            connection.execute(
                "INSERT INTO organizations(organization_id,name,slug,created_at) VALUES(?,?,?,?)",
                (organization_id, organization_name, slug, _iso(now)),
            )
            connection.execute(
                """
                INSERT INTO users(
                    user_id,email,display_name,password_hash,active,
                    password_change_required,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?)
                """,
                (
                    user_id,
                    email.strip().lower(),
                    display_name.strip(),
                    hash_password(password),
                    1,
                    0,
                    _iso(now),
                    _iso(now),
                ),
            )
            connection.execute(
                """
                INSERT INTO organization_memberships(
                    user_id,organization_id,role,created_at
                ) VALUES(?,?,?,?)
                """,
                (user_id, organization_id, Role.PLATFORM_ADMIN.value, _iso(now)),
            )
            from app.data_engineering.catalog import list_study_areas

            for area in list_study_areas():
                connection.execute(
                    """
                    INSERT OR IGNORE INTO study_area_access(
                        organization_id,study_area_id,granted_at
                    ) VALUES(?,?,?)
                    """,
                    (organization_id, area.study_area_id, _iso(now)),
                )
    return get_user_by_id(user_id)


def get_user_by_id(user_id: str) -> UserRecord:
    with _LOCK:
        with connect() as connection:
            row = connection.execute(
                """
                SELECT u.*, o.organization_id, o.name AS organization_name,
                       m.role
                FROM users u
                JOIN organization_memberships m ON m.user_id=u.user_id
                JOIN organizations o ON o.organization_id=m.organization_id
                WHERE u.user_id=? AND u.active=1
                """,
                (user_id,),
            ).fetchone()
    if row is None:
        raise LookupError("unknown user")
    return UserRecord(
        user_id=row["user_id"],
        email=row["email"],
        display_name=row["display_name"],
        organization_id=row["organization_id"],
        organization_name=row["organization_name"],
        role=Role(row["role"]),
        active=bool(row["active"]),
        password_change_required=bool(row["password_change_required"]),
    )


def authenticate_user(email: str, password: str, ip_address: str) -> UserRecord | None:
    normalized = email.strip().lower()
    now = _now()
    cutoff = now - timedelta(minutes=15)
    attempt_id = "lat-" + secrets.token_hex(12)
    with _LOCK:
        with connect() as connection:
            recent = connection.execute(
                """
                SELECT COUNT(*) AS count FROM login_attempts
                WHERE email=? AND ip_address=? AND attempted_at>=?
                """,
                (normalized, ip_address, _iso(cutoff)),
            ).fetchone()
            if recent is not None and int(recent["count"]) >= 10:
                raise ValueError("Too many authentication attempts. Try again later.")
            row = connection.execute(
                """
                SELECT u.password_hash, u.user_id
                FROM users u WHERE u.email=? AND u.active=1
                """,
                (normalized,),
            ).fetchone()
            valid = False
            if row is not None:
                valid = verify_password(row["password_hash"], password)
            connection.execute(
                """
                INSERT INTO login_attempts(
                    attempt_id,email,ip_address,attempted_at,succeeded
                ) VALUES(?,?,?,?,?)
                """,
                (attempt_id, normalized, ip_address, _iso(now), 1 if valid else 0),
            )
    if not valid:
        return None
    assert row is not None
    return get_user_by_id(row["user_id"])


def create_session(user: UserRecord) -> tuple[str, str, datetime]:
    settings = get_settings()
    raw = secure_token()
    csrf = secure_token()
    now = _now()
    expires = now + timedelta(minutes=settings.auth_session_minutes)
    idle_expires = now + timedelta(minutes=settings.auth_idle_minutes)
    with _LOCK:
        with connect() as connection:
            connection.execute(
                """
                INSERT INTO sessions(
                    session_hash,user_id,organization_id,csrf_hash,
                    created_at,expires_at,idle_expires_at
                ) VALUES(?,?,?,?,?,?,?)
                """,
                (
                    _digest(raw),
                    user.user_id,
                    user.organization_id,
                    _digest(csrf),
                    _iso(now),
                    _iso(expires),
                    _iso(idle_expires),
                ),
            )
    return raw, csrf, expires


def get_session(raw_session: str) -> tuple[Principal, datetime] | None:
    now = _now()
    settings = get_settings()
    with _LOCK:
        with connect() as connection:
            row = connection.execute(
                """
                SELECT s.*, u.email,u.display_name,u.active,u.password_change_required,
                       o.name AS organization_name,m.role
                FROM sessions s
                JOIN users u ON u.user_id=s.user_id
                JOIN organizations o ON o.organization_id=s.organization_id
                JOIN organization_memberships m
                  ON m.user_id=s.user_id AND m.organization_id=s.organization_id
                WHERE s.session_hash=? AND u.active=1
                """,
                (_digest(raw_session),),
            ).fetchone()
            if row is None:
                return None
            expires = datetime.fromisoformat(row["expires_at"])
            idle_expires = datetime.fromisoformat(row["idle_expires_at"])
            if expires <= now or idle_expires <= now:
                connection.execute(
                    "DELETE FROM sessions WHERE session_hash=?",
                    (_digest(raw_session),),
                )
                return None
            idle_expires = now + timedelta(minutes=settings.auth_idle_minutes)
            connection.execute(
                "UPDATE sessions SET idle_expires_at=? WHERE session_hash=?",
                (_iso(idle_expires), _digest(raw_session)),
            )
            principal = Principal(
                user_id=row["user_id"],
                email=row["email"],
                display_name=row["display_name"],
                organization_id=row["organization_id"],
                organization_name=row["organization_name"],
                role=Role(row["role"]),
            )
    return principal, expires


def validate_csrf(raw_session: str, csrf_token: str) -> bool:
    if not csrf_token:
        return False
    with _LOCK:
        with connect() as connection:
            row = connection.execute(
                "SELECT csrf_hash FROM sessions WHERE session_hash=?",
                (_digest(raw_session),),
            ).fetchone()
    return row is not None and secrets.compare_digest(row["csrf_hash"], _digest(csrf_token))


def rotate_session(raw_session: str, user: UserRecord) -> tuple[str, str, datetime]:
    invalidate_session(raw_session)
    return create_session(user)


def invalidate_session(raw_session: str) -> None:
    with _LOCK:
        with connect() as connection:
            connection.execute(
                "DELETE FROM sessions WHERE session_hash=?",
                (_digest(raw_session),),
            )


def can_access_study_area(principal: Principal | object, study_area_id: str) -> bool:
    if not isinstance(principal, Principal):
        # Internal UI/diagnostic calls do not cross an HTTP authorization boundary.
        return True
    if principal.role == Role.PLATFORM_ADMIN:
        return True
    with _LOCK:
        with connect() as connection:
            row = connection.execute(
                """
                SELECT 1 FROM study_area_access
                WHERE organization_id=? AND study_area_id=?
                """,
                (principal.organization_id, study_area_id),
            ).fetchone()
    return row is not None


def create_agent_session(principal: Principal) -> str:
    raw = secure_token()
    now = _now()
    payload: dict[str, Any] = {
        "session_id": raw,
        "study_area_id": None,
        "threshold_minutes": 30,
        "geographic_level": "study_area",
        "last_intent": None,
        "retrieved_indicators": [],
        "objective": None,
        "history": [],
    }
    with _LOCK:
        with connect() as connection:
            connection.execute(
                """
                INSERT INTO agent_sessions(
                    agent_session_hash,user_id,organization_id,payload,created_at,updated_at
                ) VALUES(?,?,?,?,?,?)
                """,
                (
                    _digest(raw),
                    principal.user_id,
                    principal.organization_id,
                    json.dumps(payload),
                    _iso(now),
                    _iso(now),
                ),
            )
    return raw


def get_agent_session(raw: str, principal: Principal) -> dict[str, Any] | None:
    with _LOCK:
        with connect() as connection:
            row = connection.execute(
                """
                SELECT payload FROM agent_sessions
                WHERE agent_session_hash=? AND user_id=? AND organization_id=?
                """,
                (_digest(raw), principal.user_id, principal.organization_id),
            ).fetchone()
    if row is None:
        return None
    decoded = json.loads(row["payload"])
    return decoded if isinstance(decoded, dict) else None


def save_agent_session(raw: str, principal: Principal, payload: dict[str, Any]) -> bool:
    now = _now()
    with _LOCK:
        with connect() as connection:
            cursor = connection.execute(
                """
                UPDATE agent_sessions SET payload=?,updated_at=?
                WHERE agent_session_hash=? AND user_id=? AND organization_id=?
                """,
                (
                    json.dumps(payload),
                    _iso(now),
                    _digest(raw),
                    principal.user_id,
                    principal.organization_id,
                ),
            )
    return cursor.rowcount == 1


def reset_agent_session(raw: str, principal: Principal) -> bool:
    payload: dict[str, Any] = {
        "session_id": raw,
        "study_area_id": None,
        "threshold_minutes": 30,
        "geographic_level": "study_area",
        "last_intent": None,
        "retrieved_indicators": [],
        "objective": None,
        "history": [],
    }
    return save_agent_session(raw, principal, payload)
