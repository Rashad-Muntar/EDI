# Northflank Sandbox portfolio deployment

Use one Sandbox project and keep its two service slots for FastAPI and Celery.
Use the same backend image for both services. The API listens on port 8000 and
uses `/api/v1/health/ready` as its readiness endpoint. Run the worker with
`celery -A app.worker.celery_app:celery_app worker --loglevel=INFO --concurrency=1`
and give it no public port. Run `alembic upgrade head` as a one-off job before
testing the API.

Use `nf login` with the Northflank CLI on your trusted machine and select the
Sandbox team. For automation, create a short-lived token that inherits a role
restricted to the deployment project and its services, jobs, and secret groups.
Store the token only in the local credential context. Configure the GitHub link
for this repository in the project. [Northflank CLI](https://northflank.com/docs/v1/api/use-the-cli)
· [API access](https://northflank.com/docs/v1/application/secure/grant-api-access)

Configure both services and the migration job with the Supabase PostgreSQL
session-pooler `DATABASE_URL`, the Aiven `VALKEY_URL`, `CELERY_BROKER_URL`, and
`CELERY_RESULT_BACKEND` using TLS. Append `?ssl_cert_reqs=required` to the
`rediss://` broker and backend URLs. Use the same queue configuration on the
API and worker. Store secrets in Northflank secret groups.

Set `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_STORAGE_BUCKET`, and
`SUPABASE_SECRET_KEY` for the API and worker. Use a private bucket dedicated to
this demo. Set `GENERATION_PROVIDER=gemini` and `GEMINI_API_KEY` for both services.
Upload and ask questions only about synthetic demo content. Configure a strong
`JWT_SECRET_KEY`, `APP_ENV=production`, `COOKIE_SECURE=true`, and the frontend
origin in `CORS_ORIGINS` and `INVITATION_FRONTEND_URL`.

Verify a synthetic document upload reaches `indexed`, can be downloaded by the
authorized user, appears in search, and yields a grounded answer. The frontend
API base is the API service's public HTTPS origin plus `/api/v1`. If the frontend
and backend are on separate sites, use the frontend host's same-origin API rewrite
to preserve the refresh cookie.
