"""Backend-only Neon Postgres Auth adapter. Tokens never enter history storage."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from uuid import UUID, uuid4

import psycopg2
from starlette.concurrency import run_in_threadpool

from backend.history.errors import Problem


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split(":", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return hmac.compare_digest(actual, expected)


class NeonAuth:
    """Email/password authentication backed by Neon Postgres."""

    def __init__(self, database_url: str, ttl_seconds: int = 3600):
        if not database_url or not database_url.startswith(("postgres://", "postgresql://")):
            raise ValueError("Configure a valid PostgreSQL connection string.")
        self.database_url = database_url
        self.ttl_seconds = ttl_seconds

    def _connect(self):
        return psycopg2.connect(self.database_url, connect_timeout=10)

    def _issue_session(self, cur, user_id: UUID) -> dict:
        access = secrets.token_urlsafe(32)
        refresh = secrets.token_urlsafe(32)
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=self.ttl_seconds)
        cur.execute(
            "INSERT INTO auth_sessions (access_token, refresh_token, user_id, expires_at) "
            "VALUES (%s, %s, %s, %s)",
            (access, refresh, str(user_id), expires_at),
        )
        return {
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": self.ttl_seconds,
            "token_type": "bearer",
        }

    def _session_sync(self, path: str, body: dict) -> dict:
        try:
            with self._connect() as conn, conn.cursor() as cur:
                if path == "signup":
                    email = str(body.get("email", "")).strip().lower()
                    password = str(body.get("password", ""))
                    if not email or len(password) < 6:
                        raise Problem(401, "AUTH_FAILED", "Credentials were rejected.")
                    cur.execute("SELECT id FROM auth_users WHERE email = %s", (email,))
                    if cur.fetchone() is not None:
                        raise Problem(401, "AUTH_FAILED", "Credentials were rejected or already registered.")
                    user_id = uuid4()
                    cur.execute(
                        "INSERT INTO auth_users (id, email, password_hash) VALUES (%s, %s, %s)",
                        (str(user_id), email, _hash_password(password)),
                    )
                    return self._issue_session(cur, user_id)

                if path == "token?grant_type=password":
                    email = str(body.get("email", "")).strip().lower()
                    password = str(body.get("password", ""))
                    cur.execute(
                        "SELECT id, password_hash FROM auth_users WHERE email = %s",
                        (email,),
                    )
                    row = cur.fetchone()
                    if row is None or not _verify_password(password, row[1]):
                        raise Problem(401, "AUTH_FAILED", "Credentials were rejected or expired.")
                    return self._issue_session(cur, UUID(str(row[0])))

                if path == "token?grant_type=refresh_token":
                    refresh = str(body.get("refresh_token", ""))
                    cur.execute(
                        "DELETE FROM auth_sessions WHERE refresh_token = %s RETURNING user_id",
                        (refresh,),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise Problem(401, "AUTH_FAILED", "Credentials were rejected or expired.")
                    return self._issue_session(cur, UUID(str(row[0])))

                raise Problem(400, "AUTH_FAILED", "Unsupported auth operation.")
        except Problem:
            raise
        except psycopg2.Error as exc:
            raise Problem(503, "AUTH_UNAVAILABLE", "Authentication is unavailable.") from exc

    def _identity_sync(self, bearer: str) -> str:
        try:
            with self._connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT user_id FROM auth_sessions WHERE access_token = %s AND expires_at > NOW()",
                    (bearer,),
                )
                row = cur.fetchone()
                if row is None:
                    raise Problem(401, "AUTH_FAILED", "Credentials were rejected or expired.")
                return str(UUID(str(row[0])))
        except Problem:
            raise
        except psycopg2.Error as exc:
            raise Problem(503, "AUTH_UNAVAILABLE", "Authentication is unavailable.") from exc

    def _logout_sync(self, bearer: str) -> None:
        try:
            with self._connect() as conn, conn.cursor() as cur:
                cur.execute("DELETE FROM auth_sessions WHERE access_token = %s", (bearer,))
        except psycopg2.Error as exc:
            raise Problem(503, "AUTH_UNAVAILABLE", "Authentication is unavailable.") from exc

    async def call(self, path, *, body=None, bearer=None):
        if path.startswith("logout"):
            if not bearer:
                raise Problem(401, "AUTH_FAILED", "Sign in to continue.")
            await run_in_threadpool(self._logout_sync, bearer)
            return {}
        return await self.session(path, body or {})

    async def identity(self, bearer):
        if not bearer:
            raise Problem(401, "AUTH_FAILED", "Sign in to continue.")
        return await run_in_threadpool(self._identity_sync, bearer)

    async def session(self, path, body):
        return await run_in_threadpool(self._session_sync, path, body)
