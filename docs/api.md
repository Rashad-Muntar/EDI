# API Reference (Phase 1)

Interactive OpenAPI documentation is served automatically at `/docs` and `/openapi.json` when running the FastAPI server.

Base prefix: `/api/v1`

## Error Envelope

All error responses return a consistent JSON structure with a correlation ID header (`X-Correlation-ID`):

```json
{
  "error": {
    "code": "AUTH_INVALID_CREDENTIALS",
    "message": "Invalid email or password.",
    "correlation_id": "9f1d4e6a-0c8b-4a3a-9e3c-2f6b7a1d8e01",
    "details": null
  }
}
```

## Endpoints

### Health
- `GET /health/live` — Liveness probe (`200`).
- `GET /health/ready` — Readiness probe checking PostgreSQL & Valkey (`200` or `503`).

### Authentication
- `POST /auth/login` — Authenticate with email/password; returns Bearer access token and sets `HttpOnly` rotating refresh cookie.
- `POST /auth/refresh` — Rotate refresh token (cookie or body) and issue a new access token.
- `POST /auth/logout` — Revoke the backing `auth_sessions` record immediately and clear the refresh cookie (`204`).
- `POST /auth/switch-organization` — Switch active organization context after verifying membership (or Super Admin).
- `GET /auth/me` — Current user profile, active organization, role, and memberships.

### Organizations
- `GET /organizations` — List all organizations (**Platform Super Admin**).
- `POST /organizations` — Create organization + optional `initial_admin` atomically (**Platform Super Admin**).
- `GET /organizations/{org_id}` — Organization details (**Member** or **Super Admin**; `404` on cross-tenant probe).
- `PATCH /organizations/{org_id}` — Update or deactivate organization; deactivating revokes org-scoped sessions (**Platform Super Admin**).
- `GET /organizations/{org_id}/audit-events` — Paginated org audit trail (**Org Admin** or **Super Admin**; `404` cross-tenant, `403` employee).

### Users (Organization-Scoped)
- `GET /organizations/{org_id}/users` — List org members (**Org Admin** or **Super Admin**).
- `POST /organizations/{org_id}/users` — Create new user & membership (**Org Admin** or **Super Admin**; only Super Admin can attach existing users).
- `PATCH /organizations/{org_id}/users/{user_id}` — Update full name, role, or membership status (prevents demoting last active `org_admin`).
- `POST /organizations/{org_id}/users/{user_id}/deactivate` — Deactivate membership and revoke active sessions for `org_id`.
