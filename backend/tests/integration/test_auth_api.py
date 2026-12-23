from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditEvent
from app.modules.auth.models import AuthSession
from app.modules.organizations.models import Organization


@pytest.mark.asyncio
async def test_login_me_refresh_rotation_and_logout_revocation(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    seed_data: dict[str, object],
) -> None:
    org_a = seed_data["org_a"]
    assert isinstance(org_a, Organization)

    # AC-001: Valid active user authenticates
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "ADMIN@ACME.EXAMPLE.COM", "password": seed_data["password"]},
    )
    assert login_resp.status_code == 200
    body = login_resp.json()
    access_token = body["access_token"]
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == "admin@acme.example.com"
    assert body["user"]["active_organization_id"] == str(org_a.id)
    assert body["user"]["active_organization_role"] == "org_admin"

    # Refresh cookie must be HttpOnly
    set_cookie = login_resp.headers.get("set-cookie", "")
    assert "httponly" in set_cookie.lower()
    old_refresh = login_resp.cookies.get("edi_refresh_token")
    assert old_refresh is not None

    # /me works with valid Bearer token
    me_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "admin@acme.example.com"

    # Refresh rotates refresh token
    refresh_resp = await client.post("/api/v1/auth/refresh")
    assert refresh_resp.status_code == 200
    new_access = refresh_resp.json()["access_token"]
    new_refresh = refresh_resp.cookies.get("edi_refresh_token")
    assert new_refresh is not None and new_refresh != old_refresh

    # Replaying old rotated refresh token MUST fail
    client.cookies.set("edi_refresh_token", old_refresh)
    replay_resp = await client.post("/api/v1/auth/refresh")
    assert replay_resp.status_code == 401

    # Logout immediately revokes both access and refresh tokens (FR-002)
    client.cookies.set("edi_refresh_token", new_refresh)
    logout_resp = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert logout_resp.status_code == 204

    me_after = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert me_after.status_code == 401

    client.cookies.set("edi_refresh_token", new_refresh)
    refresh_after = await client.post("/api/v1/auth/refresh")
    assert refresh_after.status_code == 401

    # Audit trail recorded login & logout without storing secrets (FR-008)
    events = (await db_session.execute(select(AuditEvent))).scalars().all()
    event_types = {e.event_type for e in events}
    assert "auth.login.succeeded" in event_types
    assert "auth.logout" in event_types
    assert "auth.refresh.failed" in event_types


@pytest.mark.asyncio
async def test_invalid_and_inactive_login_create_no_session(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    seed_data: dict[str, object],
) -> None:
    # AC-002: Wrong password, unknown email, and inactive user all return identical 401 error
    r1 = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@acme.example.com", "password": "wrong-password"},
    )
    r2 = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@acme.example.com", "password": "wrong-password"},
    )
    r3 = await client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@acme.example.com", "password": seed_data["password"]},
    )
    for resp in (r1, r2, r3):
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"
        assert resp.json()["error"]["message"] == "Invalid email or password."

    sessions = (await db_session.execute(select(AuthSession))).scalars().all()
    assert sessions == []


@pytest.mark.asyncio
async def test_switch_organization_enforces_membership(
    client: httpx.AsyncClient,
    seed_data: dict[str, object],
) -> None:
    org_a = seed_data["org_a"]
    org_b = seed_data["org_b"]
    assert isinstance(org_a, Organization) and isinstance(org_b, Organization)

    # Multi-org user can switch between Org A and Org B
    multi_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "multi@both.example.com", "password": seed_data["password"]},
    )
    assert multi_login.status_code == 200
    token = multi_login.json()["access_token"]

    sw_b = await client.post(
        "/api/v1/auth/switch-organization",
        headers={"Authorization": f"Bearer {token}"},
        json={"organization_id": str(org_b.id)},
    )
    assert sw_b.status_code == 200
    assert sw_b.json()["user"]["active_organization_id"] == str(org_b.id)
    assert sw_b.json()["user"]["active_organization_role"] == "org_admin"

    # Single-org Acme user cannot switch into Beacon (FR-006)
    acme_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@acme.example.com", "password": seed_data["password"]},
    )
    acme_token = acme_login.json()["access_token"]

    sw_forbidden = await client.post(
        "/api/v1/auth/switch-organization",
        headers={"Authorization": f"Bearer {acme_token}"},
        json={"organization_id": str(org_b.id)},
    )
    assert sw_forbidden.status_code == 403
