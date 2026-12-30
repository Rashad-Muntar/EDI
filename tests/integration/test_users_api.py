from __future__ import annotations

import httpx
import pytest

from app.modules.organizations.models import Organization


async def _login(client: httpx.AsyncClient, email: str, password: str) -> str:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return str(resp.json()["access_token"])


@pytest.mark.asyncio
async def test_org_admin_user_management_and_deactivation(
    client: httpx.AsyncClient,
    seed_data: dict[str, object],
) -> None:
    org_a = seed_data["org_a"]
    assert isinstance(org_a, Organization)
    pw = str(seed_data["password"])

    admin_token = await _login(client, "admin@acme.example.com", pw)
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Create employee in Org A (FR-005)
    create_resp = await client.post(
        f"/api/v1/organizations/{org_a.id}/users",
        headers=headers,
        json={
            "email": "new.user@acme.example.com",
            "full_name": "New Analyst",
            "password": "AnalystPassword123!",
            "role": "employee",
        },
    )
    assert create_resp.status_code == 201
    new_user_id = create_resp.json()["user_id"]
    assert create_resp.json()["role"] == "employee"

    # New user can sign in
    new_user_token = await _login(client, "new.user@acme.example.com", "AnalystPassword123!")

    # Promote to org_admin
    promote_resp = await client.patch(
        f"/api/v1/organizations/{org_a.id}/users/{new_user_id}",
        headers=headers,
        json={"role": "org_admin"},
    )
    assert promote_resp.status_code == 200
    assert promote_resp.json()["role"] == "org_admin"

    # Deactivate user -> active session immediately revoked
    deactivate_resp = await client.post(
        f"/api/v1/organizations/{org_a.id}/users/{new_user_id}/deactivate",
        headers=headers,
    )
    assert deactivate_resp.status_code == 200
    assert deactivate_resp.json()["membership_active"] is False

    me_after = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_user_token}"},
    )
    assert me_after.status_code == 401


@pytest.mark.asyncio
async def test_cannot_demote_last_active_org_admin(
    client: httpx.AsyncClient,
    seed_data: dict[str, object],
) -> None:
    org_a = seed_data["org_a"]
    acme_admin = seed_data["acme_admin"]
    assert isinstance(org_a, Organization)
    pw = str(seed_data["password"])

    acme_token = await _login(client, "admin@acme.example.com", pw)
    headers = {"Authorization": f"Bearer {acme_token}"}

    # acme_admin is the sole active org_admin in Org A (multi_user is employee there)
    list_resp = await client.get(f"/api/v1/organizations/{org_a.id}/users", headers=headers)
    assert list_resp.status_code == 200
    admin_id = str(acme_admin.id)

    demote_resp = await client.patch(
        f"/api/v1/organizations/{org_a.id}/users/{admin_id}",
        headers=headers,
        json={"role": "employee"},
    )
    assert demote_resp.status_code == 409
    assert demote_resp.json()["error"]["code"] == "LAST_ORG_ADMIN"
