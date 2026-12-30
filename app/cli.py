from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import dispose_engine, get_session_factory
from app.modules.auth.service import normalize_email
from app.modules.organizations.models import Organization, OrganizationMembership
from app.modules.users.models import User
from app.modules.users.schemas import OrgRole


class TestMembership(BaseModel):
    role: OrgRole
    is_active: bool = True


class TestUser(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    is_super_admin: bool = False
    is_active: bool = True
    memberships: dict[str, TestMembership] = Field(default_factory=dict)


class TestSeed(BaseModel):
    password: str = Field(min_length=10, max_length=256)
    organizations: dict[str, str]
    users: dict[str, TestUser]


async def seed_test_users(path: Path) -> None:
    if get_settings().app_env not in {"development", "testing"}:
        raise RuntimeError("seed-test-users is only available in development and testing.")

    seed = TestSeed.model_validate_json(path.read_text(encoding="utf-8"))
    created = 0
    skipped = 0
    session_factory = get_session_factory()
    async with session_factory.begin() as db:
        organizations: dict[str, Organization] = {}
        for slug, name in seed.organizations.items():
            org = await db.scalar(select(Organization).where(Organization.slug == slug))
            if org is None:
                org = Organization(slug=slug, name=name)
                db.add(org)
                await db.flush()
            organizations[slug] = org

        for account in seed.users.values():
            email = normalize_email(str(account.email))
            if await db.scalar(select(User.id).where(User.email == email)) is not None:
                skipped += 1
                continue

            user = User(
                email=email,
                full_name=account.full_name,
                password_hash=hash_password(seed.password),
                is_super_admin=account.is_super_admin,
                is_active=account.is_active,
            )
            db.add(user)
            await db.flush()
            for slug, membership in account.memberships.items():
                db.add(
                    OrganizationMembership(
                        organization_id=organizations[slug].id,
                        user_id=user.id,
                        role=membership.role,
                        is_active=membership.is_active,
                    )
                )
            created += 1

    print(f"Created {created} test users. Skipped {skipped} existing users.")


async def seed_super_admin(*, email: str, password: str, full_name: str) -> None:
    """Idempotently create or promote a Platform Super Admin account."""
    if not email or not password:
        raise ValueError("Both email and password are required to seed a super admin.")
    if len(password) < 10:
        raise ValueError("Super admin password must be at least 10 characters.")

    normalized = normalize_email(email)
    session_factory = get_session_factory()
    async with session_factory() as db:
        existing = (
            await db.execute(select(User).where(User.email == normalized))
        ).scalar_one_or_none()
        if existing is not None:
            existing.is_super_admin = True
            existing.is_active = True
            existing.full_name = full_name
            await db.commit()
            print(f"Updated existing super admin: {normalized}")
            return

        user = User(
            email=normalized,
            full_name=full_name,
            password_hash=hash_password(password),
            is_super_admin=True,
            is_active=True,
        )
        db.add(user)
        await db.commit()
        print(f"Created super admin: {normalized}")


async def seed_demo() -> None:
    """Seed two demo organizations and sample users (refused in production)."""
    settings = get_settings()
    if settings.app_env == "production":
        raise RuntimeError("seed-demo must not be run in production.")

    demo_password = os.environ.get("SEED_DEMO_PASSWORD", "DemoPass123!")
    orgs_data = [
        ("Acme Insurance", "acme-insurance"),
        ("Beacon Mutual", "beacon-mutual"),
    ]
    users_data = [
        ("admin@acme.example", "Acme Admin", "acme-insurance", "org_admin"),
        ("analyst@acme.example", "Acme Employee", "acme-insurance", "employee"),
        ("admin@beacon.example", "Beacon Admin", "beacon-mutual", "org_admin"),
        ("analyst@beacon.example", "Beacon Employee", "beacon-mutual", "employee"),
    ]

    session_factory = get_session_factory()
    async with session_factory() as db:
        org_map: dict[str, Organization] = {}
        for name, slug in orgs_data:
            org = (
                await db.execute(select(Organization).where(Organization.slug == slug))
            ).scalar_one_or_none()
            if org is None:
                org = Organization(name=name, slug=slug, is_active=True)
                db.add(org)
                await db.flush()
            org_map[slug] = org

        for email, full_name, slug, role in users_data:
            user = (
                await db.execute(select(User).where(User.email == email))
            ).scalar_one_or_none()
            if user is None:
                user = User(
                    email=email,
                    full_name=full_name,
                    password_hash=hash_password(demo_password),
                    is_active=True,
                )
                db.add(user)
                await db.flush()

            org = org_map[slug]
            membership = (
                await db.execute(
                    select(OrganizationMembership).where(
                        OrganizationMembership.organization_id == org.id,
                        OrganizationMembership.user_id == user.id,
                    )
                )
            ).scalar_one_or_none()
            if membership is None:
                db.add(
                    OrganizationMembership(
                        organization_id=org.id,
                        user_id=user.id,
                        role=role,
                        is_active=True,
                    )
                )

        await db.commit()
        print("Seeded demo organizations and users (Acme Insurance, Beacon Mutual).")


def main() -> None:
    parser = argparse.ArgumentParser(description="EDI Platform CLI utilities")
    sub = parser.add_subparsers(dest="command", required=True)

    admin_cmd = sub.add_parser("seed-super-admin", help="Create or update a super admin")
    admin_cmd.add_argument("--email", default=os.environ.get("SEED_SUPER_ADMIN_EMAIL", ""))
    admin_cmd.add_argument("--password", default=os.environ.get("SEED_SUPER_ADMIN_PASSWORD", ""))
    admin_cmd.add_argument(
        "--name",
        default=os.environ.get("SEED_SUPER_ADMIN_NAME", "Platform Super Admin"),
    )

    sub.add_parser("seed-demo", help="Seed development demo organizations and users")
    test_cmd = sub.add_parser("seed-test-users", help="Create local test accounts from JSON")
    test_cmd.add_argument("--file", type=Path, default=Path("seed/test-users.json"))

    args = parser.parse_args()

    async def _run() -> None:
        try:
            if args.command == "seed-super-admin":
                await seed_super_admin(
                    email=args.email,
                    password=args.password,
                    full_name=args.name,
                )
            elif args.command == "seed-demo":
                await seed_demo()
            elif args.command == "seed-test-users":
                await seed_test_users(args.file)
        finally:
            await dispose_engine()

    asyncio.run(_run())


if __name__ == "__main__":
    main()
