from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.errors import UnauthorizedError

_password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)
# Precomputed Argon2id hash used to equalize login timing when an email is unknown.
_DUMMY_PASSWORD_HASH = _password_hasher.hash("dummy-password-for-timing-equalization")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id (NFR-SEC-001)."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Perform a dummy Argon2id check when a user record does not exist."""
    verify_password(plain_password, _DUMMY_PASSWORD_HASH)


def generate_refresh_token() -> tuple[str, str]:
    """Return (raw_opaque_token, sha256_hex_digest)."""
    raw = secrets.token_urlsafe(48)
    return raw, hash_refresh_token(raw)


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left, right)


def create_access_token(
    *,
    subject: str,
    session_id: str,
    active_org_id: str | None,
    is_super_admin: bool,
    secret_key: str,
    ttl_minutes: int,
    algorithm: str = "HS256",
) -> str:
    """Issue a short-lived signed JWT access token bound to a server-side session."""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "sid": session_id,
        "org": active_org_id,
        "adm": is_super_admin,
        "typ": "access",
        "iat": now,
        "exp": now + timedelta(minutes=ttl_minutes),
    }
    return jwt.encode(payload, secret_key, algorithm=algorithm)


def decode_access_token(
    token: str,
    *,
    secret_key: str,
    algorithm: str = "HS256",
) -> dict[str, Any]:
    """Decode and validate an access token, rejecting expired or non-access tokens."""
    try:
        payload = jwt.decode(token, secret_key, algorithms=[algorithm])
    except jwt.PyJWTError as exc:
        raise UnauthorizedError(
            "Invalid or expired access token.",
            code="AUTH_INVALID_TOKEN",
        ) from exc

    if payload.get("typ") != "access" or not payload.get("sub") or not payload.get("sid"):
        raise UnauthorizedError(
            "Invalid access token payload.",
            code="AUTH_INVALID_TOKEN",
        )
    return payload
