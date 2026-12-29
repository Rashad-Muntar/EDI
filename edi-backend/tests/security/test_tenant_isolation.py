from __future__ import annotations

import uuid

import httpx
import pytest

from app.modules.organizations.models import Organization


async def _login(client: httpx.AsyncClient, email: str, password: str) -> str:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return str(resp.json()["access_token"])


@pytest.mark.asyncio
async def test_employee_blocked_from_admin_endpoints(
    client: httpx.AsyncClient,
    seed_data: dict[str, object],
) -> None:
    """AC-003: An Employee cannot access admin-only endpoints."""
    org_a = seed_data["org_a"]
    assert isinstance(org_a, Organization)
    pw = str(seed_data["password"])

    emp_token = await _login(client, "emp@acme.example.com", pw)
    headers = {"Authorization": f"Bearer {emp_token}"}

    assert (await client.get("/api/v1/organizations", headers=headers)).status_code == 403
    assert (
        await client.post(
            "/api/v1/organizations",
            headers=headers,
            json={"name": "Rogue Org", "slug": "rogue-org"},
        )
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/organizations/{org_a.id}/users", headers=headers)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/organizations/{org_a.id}/audit-events", headers=headers)
    ).status_code == 403

    # Employee can still view summary of their own organization
    own_org = await client.get(f"/api/v1/organizations/{org_a.id}", headers=headers)
    assert own_org.status_code == 200


@pytest.mark.asyncio
async def test_cross_tenant_idor_returns_404_and_no_enumeration(
    client: httpx.AsyncClient,
    seed_data: dict[str, object],
) -> None:
    """AC-004 / FR-015: Org A admin probing Org B IDs gets 404 (indistinguishable from missing)."""
    org_a = seed_data["org_a"]
    org_b = seed_data["org_b"]
    beacon_admin = seed_data["beacon_admin"]
    assert isinstance(org_a, Organization) and isinstance(org_b, Organization)
    pw = str(seed_data["password"])

    acme_token = await _login(client, "admin@acme.example.com", pw)
    headers = {"Authorization": f"Bearer {acme_token}"}
    random_org_id = uuid.uuid4()
    beacon_admin_id = str(beacon_admin.id)

    # Probing Org B returns 404, same as random non-existent org ID
    for target in (
        f"/api/v1/organizations/{org_b.id}",
        f"/api/v1/organizations/{org_b.id}/users",
        f"/api/v1/organizations/{org_b.id}/audit-events",
        f"/api/v1/organizations/{random_org_id}",
    ):
        assert (await client.get(target, headers=headers)).status_code == 404

    assert (
        await client.patch(
            f"/api/v1/organizations/{org_b.id}/users/{beacon_admin_id}",
            headers=headers,
            json={"role": "employee"},
        )
    ).status_code == 404

    assert (
        await client.post(
            f"/api/v1/organizations/{org_b.id}/users/{beacon_admin_id}/deactivate",
            headers=headers,
        )
    ).status_code == 404

    # Org A admin cannot attach or enumerate Beacon's user email in Org A
    enum_resp = await client.post(
        f"/api/v1/organizations/{org_a.id}/users",
        headers=headers,
        json={
            "email": "admin@beacon.example.com",
            "full_name": "Beacon Probe",
            "password": "SomePassword123!",
            "role": "employee",
        },
    )
    assert enum_resp.status_code == 409
    assert enum_resp.json()["error"]["code"] == "USER_EMAIL_CONFLICT"

    # Org A admin cannot call Super Admin endpoints
    assert (await client.get("/api/v1/organizations", headers=headers)).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/organizations/{org_b.id}",
            headers=headers,
            json={"is_active": False},
        )
    ).status_code == 403
