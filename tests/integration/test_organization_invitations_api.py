from __future__ import annotations

from datetime import timedelta
from hashlib import sha256

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.modules.organizations.models import Organization
from app.modules.users.models import OrganizationInvitation, User


@pytest.fixture(autouse=True)
def sent_invitation_emails(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    emails: list[dict[str, str]] = []

    def capture(_settings: object, **message: str) -> None:
        emails.append(message)

    monkeypatch.setattr("app.modules.users.service.send_invitation_email", capture)
    return emails


async def _login(client: httpx.AsyncClient, email: str, password: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _path(org: object) -> str:
    assert isinstance(org, Organization)
    return f"/api/v1/organizations/{org.id}/users/invitations"


async def test_new_invitee_gets_assigned_membership_and_token_is_single_use(
    client: httpx.AsyncClient,
    seed_data: dict[str, object],
    db_session: AsyncSession,
    sent_invitation_emails: list[dict[str, str]],
) -> None:
    path = _path(seed_data["org_a"])
    headers = await _login(client, "admin@acme.example.com", "StrongPass123!")
    created = await client.post(
        path, headers=headers, json={"email": "New.User@example.org", "role": "org_admin"}
    )
    assert created.status_code == 201
    assert created.headers["cache-control"] == "no-store"
    invitation = created.json()
    assert invitation["email"] == "new.user@example.org"
    assert invitation["status"] == "pending"
    row = (await db_session.scalars(select(OrganizationInvitation))).one()
    assert row.token_hash == sha256(invitation["token"].encode()).hexdigest()
    assert sent_invitation_emails[0]["email"] == invitation["email"]
    assert sent_invitation_emails[0]["token"] == invitation["token"]
    preview = await client.post(f"{path}/preview", json={"token": invitation["token"]})
    assert preview.status_code == 200
    assert preview.headers["cache-control"] == "no-store"
    assert preview.json()["existing_account"] is False
    assert "authorized" in preview.json()["terms"]
    assert row.accepted_at is None

    listed = await client.get(path, headers=headers, params={"limit": 1})
    assert listed.status_code == 200
    assert listed.json()["items"] == [{k: v for k, v in invitation.items() if k != "token"}]
    duplicate = await client.post(path, headers=headers, json={"email": invitation["email"]})
    assert duplicate.status_code == 409

    credentials = {
        "token": invitation["token"], "password": "InviteePass123!", "terms_accepted": True
    }
    assert (await client.post(f"{path}/accept", json=credentials)).status_code == 422
    assert (
        await client.post(f"{_path(seed_data['org_b'])}/accept", json=credentials)
    ).status_code == 404
    accepted = await client.post(
        f"{path}/accept", json={**credentials, "full_name": " New User ", "role": "employee"}
    )
    assert accepted.status_code == 200
    assert accepted.json()["role"] == "org_admin"
    assert accepted.json()["full_name"] == "New User"
    assert (await client.post(f"{path}/accept", json=credentials)).status_code == 404
    await _login(client, invitation["email"], credentials["password"])

    listed = await client.get(path, headers=headers)
    assert listed.json()["items"][0]["status"] == "accepted"
    audit_path = path.removesuffix("/users/invitations") + "/audit-events"
    events = (await client.get(audit_path, headers=headers)).json()["items"]
    invitation_events = [event for event in events if event["target_id"] == invitation["id"]]
    assert {event["event_type"] for event in invitation_events} == {
        "user.invitation_created",
        "user.invitation_accepted",
    }
    assert credentials["token"] not in str(invitation_events)
    assert credentials["password"] not in str(invitation_events)


async def test_existing_invitee_proves_account_ownership_without_resetting_password(
    client: httpx.AsyncClient, seed_data: dict[str, object], db_session: AsyncSession
) -> None:
    path = _path(seed_data["org_a"])
    headers = await _login(client, "admin@acme.example.com", "StrongPass123!")
    email = "admin@beacon.example.com"
    user = (await db_session.scalars(select(User).where(User.email == email))).one()
    before = user.password_hash
    response = await client.post(path, headers=headers, json={"email": email})
    assert response.status_code == 201
    token = response.json()["token"]

    preview = await client.post(f"{path}/preview", json={"token": token})
    assert preview.json()["existing_account"] is True
    denied = await client.post(
        f"{path}/accept", json={"token": token, "password": "wrong", "terms_accepted": True}
    )
    assert denied.status_code == 401
    accepted = await client.post(
        f"{path}/accept",
        json={
            "token": token,
            "password": "StrongPass123!",
            "full_name": "Other",
            "terms_accepted": True,
        },
    )
    assert accepted.status_code == 200
    assert accepted.json()["user_id"] == str(user.id)
    assert accepted.json()["role"] == "employee"
    assert accepted.json()["full_name"] == "Beacon Admin"
    assert user.password_hash == before
    assert (await client.post(path, headers=headers, json={"email": email})).status_code == 409


async def test_active_account_without_memberships_can_accept_an_invitation(
    client: httpx.AsyncClient, seed_data: dict[str, object], db_session: AsyncSession
) -> None:
    path = _path(seed_data["org_a"])
    headers = await _login(client, "admin@acme.example.com", "StrongPass123!")
    existing_user = seed_data["acme_employee"]
    assert isinstance(existing_user, User)
    user = User(
        email="no-membership@example.org",
        full_name="Existing User",
        password_hash=existing_user.password_hash,
    )
    db_session.add(user)
    await db_session.commit()
    credentials = {"email": user.email, "password": "StrongPass123!"}
    assert (await client.post("/api/v1/auth/login", json=credentials)).status_code == 401

    response = await client.post(path, headers=headers, json={"email": user.email})
    assert response.status_code == 201
    accepted = await client.post(
        f"{path}/accept",
        json={
            "token": response.json()["token"],
            "password": credentials["password"],
            "terms_accepted": True,
        },
    )
    assert accepted.status_code == 200
    assert accepted.json()["user_id"] == str(user.id)
    await _login(client, user.email, credentials["password"])


async def test_invitation_scope_revocation_and_expiration(
    client: httpx.AsyncClient, seed_data: dict[str, object], db_session: AsyncSession
) -> None:
    path = _path(seed_data["org_a"])
    other_path = _path(seed_data["org_b"])
    org_admin = await _login(client, "admin@acme.example.com", "StrongPass123!")
    employee = await _login(client, "emp@acme.example.com", "StrongPass123!")
    other_admin = await _login(client, "admin@beacon.example.com", "StrongPass123!")
    payload = {"email": "invitee@example.org"}
    assert (await client.post(path, json=payload)).status_code == 401
    assert (await client.post(path, headers=employee, json=payload)).status_code == 403
    assert (await client.get(path, headers=other_admin)).status_code == 404
    assert (await client.post(path, headers=other_admin, json=payload)).status_code == 404

    response = await client.post(path, headers=org_admin, json=payload)
    assert response.status_code == 201
    invitation = response.json()
    cross_org = await client.delete(f"{other_path}/{invitation['id']}", headers=other_admin)
    assert cross_org.status_code == 404
    revoke_path = f"{path}/{invitation['id']}"
    assert (await client.delete(revoke_path, headers=employee)).status_code == 403
    assert (await client.delete(revoke_path, headers=org_admin)).status_code == 204
    assert (await client.delete(revoke_path, headers=org_admin)).status_code == 204
    credentials = {
        "token": invitation["token"],
        "password": "InviteePass123!",
        "full_name": "Invitee",
        "terms_accepted": True,
    }
    assert (await client.post(f"{path}/accept", json=credentials)).status_code == 404

    replacement = await client.post(path, headers=org_admin, json=payload)
    assert replacement.status_code == 201
    pending = (await db_session.scalars(
        select(OrganizationInvitation).where(OrganizationInvitation.revoked_at.is_(None))
    )).one()
    pending.expires_at = utcnow() - timedelta(seconds=1)
    await db_session.commit()
    credentials["token"] = replacement.json()["token"]
    assert (await client.post(f"{path}/accept", json=credentials)).status_code == 404
    latest = await client.post(path, headers=org_admin, json=payload)
    assert latest.status_code == 201
    listed = await client.get(path, headers=org_admin)
    assert {item["status"] for item in listed.json()["items"]} == {"revoked", "expired", "pending"}

    org = seed_data["org_a"]
    assert isinstance(org, Organization)
    org.is_active = False
    await db_session.commit()
    credentials["token"] = latest.json()["token"]
    assert (await client.post(f"{path}/accept", json=credentials)).status_code == 404
    revoked = await db_session.scalar(select(User).where(User.email == payload["email"]))
    assert revoked is None


async def test_confirmed_rejection_closes_only_the_scoped_invitation(
    client: httpx.AsyncClient, seed_data: dict[str, object], db_session: AsyncSession
) -> None:
    path = _path(seed_data["org_a"])
    other_path = _path(seed_data["org_b"])
    admin = await _login(client, "admin@acme.example.com", "StrongPass123!")
    email = "reject-invitee@example.org"
    response = await client.post(path, headers=admin, json={"email": email})
    token = {"token": response.json()["token"]}
    assert (await client.post(f"{other_path}/preview", json=token)).status_code == 404
    assert (await client.post(f"{other_path}/reject", json=token)).status_code == 404
    assert (await client.post(f"{path}/preview", json=token)).status_code == 200
    credentials = {**token, "full_name": "Invitee", "password": "InviteePass123!"}
    assert (await client.post(f"{path}/accept", json=credentials)).status_code == 422
    assert (await client.post(f"{path}/reject", json=token)).status_code == 204
    assert (await client.post(f"{path}/reject", json=token)).status_code == 404
    assert (await client.post(f"{path}/preview", json=token)).status_code == 404
    assert (
        await client.post(f"{path}/accept", json={**credentials, "terms_accepted": True})
    ).status_code == 404
    assert (await client.get(path, headers=admin)).json()["items"][0]["status"] == "rejected"
    assert await db_session.scalar(select(User.id).where(User.email == email)) is None
    assert (await client.post(path, headers=admin, json={"email": email})).status_code == 201


async def test_email_failure_allows_invitation_retry(
    client: httpx.AsyncClient,
    seed_data: dict[str, object],
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable(*_args: object, **_kwargs: object) -> None:
        raise ConnectionRefusedError

    path = _path(seed_data["org_a"])
    admin = await _login(client, "admin@acme.example.com", "StrongPass123!")
    payload = {"email": "mail-retry@example.org"}
    with monkeypatch.context() as patch:
        patch.setattr("app.modules.users.service.send_invitation_email", unavailable)
        failed = await client.post(path, headers=admin, json=payload)
        assert failed.status_code == 503
        assert failed.json()["error"]["code"] == "INVITATION_EMAIL_UNAVAILABLE"
    assert await db_session.scalar(select(OrganizationInvitation.id)) is None
    assert (await client.post(path, headers=admin, json=payload)).status_code == 201
