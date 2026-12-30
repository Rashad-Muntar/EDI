# Enterprise Document Intelligence Platform

A local-first, multi-tenant Enterprise Document Intelligence Platform built against the Software Requirements Specification in [AGENTS.md](AGENTS.md).

## Tech Stack Baseline

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0 (async), Alembic, Pydantic v2, `uv`
- **Database & Search:** PostgreSQL 16 + `pgvector` + `citext` (with PostgreSQL FTS planned in Phase 4)
- **Queue / Cache:** Valkey 8 + Celery
- **OCR & Extraction (Phase 3):** PyMuPDF, `python-docx`, Tesseract OCR (English)
- **Local AI (Phases 4–5):** Sentence Transformers + Ollama behind pluggable provider interfaces (with deterministic fakes for fast tests)

## Quick Start (Docker Compose)

1. Copy environment variables:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Start the stack:
   ```powershell
   docker compose up --build -d
   ```
   To include the optional local Ollama container:
   ```powershell
   docker compose --profile llm up --build -d
   ```
3. Run database migrations:
   ```powershell
   docker compose exec api alembic upgrade head
   ```
4. Seed a development Platform Super Admin (and optional demo orgs):
   ```powershell
   docker compose exec api python -m app.cli seed-super-admin --email admin@example.com --password "ChangeMeNow123!" --name "Platform Super Admin"
   docker compose exec api python -m app.cli seed-demo
   ```
5. Access:
   - FastAPI OpenAPI docs: `http://localhost:8000/docs`
   - Health probes: `http://localhost:8000/api/v1/health/live` and `/api/v1/health/ready`

## Local Development & Tests

### Invitation email

Start a local inbox and open [Mailpit](http://localhost:8025) to access the
Accept and Reject links from test invitations.

```powershell
docker run --rm --name edi-mailpit -p 127.0.0.1:1025:1025 -p 127.0.0.1:8025:8025 axllent/mailpit:v1.27.8
```

The host-run API defaults to SMTP on `127.0.0.1:1025`. For the Docker API,
use `INVITATION_SMTP_HOST=host.docker.internal` as in `.env.example`.
Set `INVITATION_FRONTEND_URL` to the browser address of the frontend.
Apply the database migrations before testing invitation delivery.

### Backend (`uv`)
```powershell
uv sync --extra dev
uv run pytest tests/unit -v
uv run ruff check .
uv run mypy app
```

## Documentation

- [SRS Specification](AGENTS.md)
- [ADR 0001: Modular Monolith & Stack](docs/architecture/adr/0001-modular-monolith-and-stack.md)
- [ADR 0002: Multi-Tenancy & Auth](docs/architecture/adr/0002-multi-tenancy-and-auth.md)
- [Software & Model Licenses](docs/licenses.md)
