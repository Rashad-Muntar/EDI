from __future__ import annotations

import httpx
import pytest

from app.modules.organizations.models import Organization


async def _login(client: httpx.AsyncClient, email: str, password: str) -> str:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return str(resp.json()["access_token"])


@pytest.mark.asyncio
async def test_super_admin_org_lifecycle_and_deactivation_revokes_sessions(
    client: httpx.AsyncClient,
    seed_data: dict[str, object],
) -> None:
    pw = str(seed_data["password"])
    super_token = await _login(client, "super@platform.example.com", pw)
    headers = {"Authorization": f"Bearer {super_token}"}

    # List existing seeded organizations
    list_resp = await client.get("/api/v1/organizations", headers=headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 2

    # Create org with initial admin atomically
    create_resp = await client.post(
        "/api/v1/organizations",
        headers=headers,
        json={
            "name": "Cedar Risk Group",
            "slug": "cedar-risk",
            "initial_admin": {
                "email": "boss@cedar.example.com",
                "full_name": "Cedar Boss",
                "password": "CedarPassword123!",
            },
        },
    )
    assert create_resp.status_code == 201
    org_id = create_resp.json()["id"]

    # Duplicate slug returns 409
    dup_resp = await client.post(
        "/api/v1/organizations",
        headers=headers,
        json={"name": "Cedar Dup", "slug": "cedar-risk"},
    )
    assert dup_resp.status_code == 409

    # Initial admin can log in and access org details
    cedar_token = await _login(client, "boss@cedar.example.com", "CedarPassword123!")
    org_resp = await client.get(
        f"/api/v1/organizations/{org_id}",
        headers={"Authorization": f"Bearer {cedar_token}"},
    )
    assert org_resp.status_code == 200
    assert org_resp.json()["slug"] == "cedar-risk"

    # Deactivating org revokes Cedar Admin's active session immediately
    patch_resp = await client.patch(
        f"/api/v1/organizations/{org_id}",
        headers=headers,
        json={"is_active": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["is_active"] is False

    me_after = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {cedar_token}"},
    )
    assert me_after.status_code == 401


@pytest.mark.asyncio
async def test_org_audit_events_scoped_and_admin_only(
    client: httpx.AsyncClient,
    seed_data: dict[str, object],
) -> None:
    org_a = seed_data["org_a"]
    assert isinstance(org_a, Organization)
    pw = str(seed_data["password"])

    admin_token = await _login(client, "admin@acme.example.com", pw)
    emp_token = await _login(client, "emp@acme.example.com", pw)

    audit_resp = await client.get(
        f"/api/v1/organizations/{org_a.id}/audit-events",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert audit_resp.status_code == 200
    assert audit_resp.json()["total"] >= 1
    assert all(ev["organization_id"] == str(org_a.id) for ev in audit_resp.json()["items"])

    # Employee cannot read audit trail (AC-003)
    emp_resp = await client.get(
        f"/api/v1/organizations/{org_a.id}/audit-events",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert emp_resp.status_code == 403
