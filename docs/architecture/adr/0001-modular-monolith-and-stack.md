# ADR 0001: Modular Monolith and Open-Source Technology Stack

- **Status:** Accepted
- **Date:** 2026-12-23

## Context

The SRS (`AGENTS.md`, Section 2.1 & 2.4) specifies a local-first, zero-paid-API Enterprise Document Intelligence Platform with clear module boundaries, asynchronous background processing, tenant-scoped storage and retrieval, and replaceable AI providers. Separate microservices are explicitly not required for the initial release.

## Decision

1. **Modular monolith** FastAPI backend (`app/modules/{auth,organizations,users,audit,health,...}`) with clear service boundaries and a separate Celery worker process sharing the codebase.
2. **PostgreSQL 16 + `pgvector` + `citext`** for relational metadata, authorization filters, full-text search (Phase 4), and vector search (Phase 4) in one ACID database.
3. **Valkey 8** as the Redis-compatible Celery broker and result backend.
4. **Python 3.12** pinned in containers and `pyproject.toml` via `uv` (host may run newer Python versions).
5. **Tesseract OCR (English)** installed inside the backend/worker Docker image for local scanned-PDF processing (Phase 3).
6. **Ollama** run under an optional Docker Compose profile (`--profile llm`) behind an `LLMProvider` interface, with deterministic fake providers for unit/CI tests.
7. **Frontend** is intentionally developed outside this repository; this repo owns the backend API, workers, migrations, and docs.

## Consequences

- Single database keeps tenant scoping and authorization filters transactional and avoids distributed consistency bugs.
- Worker concurrency can still scale independently of API instances (`NFR-SCL-004`).
- Tests run fast offline without downloading or running large models.
