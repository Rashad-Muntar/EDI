from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.errors import UnauthorizedError
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)


def test_password_hash_and_verify_argon2id() -> None:
    hashed = hash_password("MyStrongPassword!99")
    assert hashed.startswith("$argon2id$")
    assert verify_password("MyStrongPassword!99", hashed) is True
    assert verify_password("WrongPassword", hashed) is False
    assert verify_password("anything", "not-a-valid-hash") is False


def test_refresh_token_generation_and_hash() -> None:
    raw, digest = generate_refresh_token()
    assert len(raw) >= 48
    assert len(digest) == 64
    assert hash_refresh_token(raw) == digest
    raw2, digest2 = generate_refresh_token()
    assert raw != raw2
    assert digest != digest2


def test_access_token_roundtrip_and_rejections() -> None:
    secret = "a" * 48
    token = create_access_token(
        subject="user-1",
        session_id="sess-1",
        active_org_id="org-1",
        is_super_admin=False,
        secret_key=secret,
        ttl_minutes=15,
    )
    payload = decode_access_token(token, secret_key=secret)
    assert payload["sub"] == "user-1"
    assert payload["sid"] == "sess-1"
    assert payload["org"] == "org-1"
    assert payload["typ"] == "access"

    with pytest.raises(UnauthorizedError):
        decode_access_token(token, secret_key="b" * 48)

    expired = jwt.encode(
        {
            "sub": "user-1",
            "sid": "sess-1",
            "typ": "access",
            "exp": datetime.now(UTC) - timedelta(seconds=10),
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(expired, secret_key=secret)

    wrong_type = jwt.encode(
        {
            "sub": "user-1",
            "sid": "sess-1",
            "typ": "refresh",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(wrong_type, secret_key=secret)
