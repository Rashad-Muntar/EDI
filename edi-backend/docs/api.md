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

### Organization invitations

Invitation administration requires an Organization Admin for the target organization or a Platform Super Admin.

- `POST /organizations/{org_id}/users/invitations` — Invite an email address with role `employee` (default) or `org_admin`. Returns `201` with the invitation ID, expiration and one-time token. Share the organization ID and token privately with the invitee. The invitation expires after seven days. An email with an existing membership or a pending invitation in this organization returns `409`.
- `GET /organizations/{org_id}/users/invitations` — List invitations with `limit` and `offset`, including pending, accepted, revoked and expired status. The creation response is the only response containing a token.
- `DELETE /organizations/{org_id}/users/invitations/{invitation_id}` — Revoke a pending invitation. Returns `204` for successful or repeated revocation.
- `POST /organizations/{org_id}/users/invitations/accept` — Submit the token and password in the JSON request body. A new user supplies `full_name` and chooses a password of at least 10 characters. An existing user supplies their current password. Successful acceptance adds the assigned membership, consumes the token and returns `200`. Users can then sign in through the regular login endpoint. Invalid, expired, revoked, used or wrong-organization tokens return `404`.
