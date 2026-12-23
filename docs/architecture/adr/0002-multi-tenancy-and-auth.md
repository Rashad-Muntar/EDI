# ADR 0002: Multi-Tenancy, RBAC, and Session Revocation

- **Status:** Accepted
- **Date:** 2026-12-23

## Context

The platform must prevent cross-organization access including via guessed identifiers (`FR-006`, `FR-015`), enforce role-based access for Platform Super Admin, Organization Admin, and Employee (`FR-004`), support immediate sign-out invalidation (`FR-002`), and hash passwords securely (`NFR-SEC-001`).

## Decision

1. **Shared multi-tenant PostgreSQL** where every tenant-owned record carries `organization_id` and every query filters explicitly by verified membership context.
2. **Cross-tenant probing returns `404 Not Found`** rather than `403 Forbidden` so guessed IDs do not disclose whether a resource exists in another organization.
3. **Role model:**
   - `platform_super_admin` is modeled via `users.is_super_admin` (platform-wide, CLI-seeded).
   - Organization roles (`org_admin`, `employee`) live on `organization_memberships` with `UNIQUE (organization_id, user_id)`.
4. **Password hashing:** Argon2id via `argon2-cffi` (`time_cost=3, memory_cost=65536, parallelism=4`).
5. **Hybrid sessions:**
   - Short-lived JWT access token (`HS256`, 15 min) carrying `sub`, `sid`, `org`, `adm`, `typ=access`.
   - Opaque random refresh token stored SHA-256-hashed in `auth_sessions`, delivered in an `HttpOnly` `SameSite=Lax` cookie, rotated on every refresh.
   - Every authenticated request checks `auth_sessions.revoked_at IS NULL`, `expires_at > now`, and `users.is_active IS TRUE` so sign-out and user deactivation take effect immediately (zero revocation window).
6. **Audit trail:** Security-relevant auth and administrative events are recorded in `audit_events` with correlation IDs and sanitized metadata (never passwords or tokens).

## Consequences

- Slight indexed PK lookup per authenticated request in exchange for instant session revocation and real-time deactivation enforcement.
- Browser apps keep access tokens in memory only and refresh tokens exclusively in `HttpOnly` cookies.
