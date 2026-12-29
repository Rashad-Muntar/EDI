# Software and Model Licenses Inventory

This document tracks open-source dependencies, infrastructure images, and planned AI libraries/models in compliance with `NFR-PORT-003`.

| Component | License | Notes / Restrictions |
| --- | --- | --- |
| FastAPI | MIT | Backend web framework |
| Uvicorn | BSD-3-Clause | ASGI server |
| Pydantic / pydantic-settings | MIT | Validation & configuration |
| SQLAlchemy | MIT | ORM / async SQL toolkit |
| Alembic | MIT | Database migrations |
| asyncpg | Apache-2.0 | PostgreSQL async driver |
| psycopg (v3) | LGPL-3.0 | PostgreSQL sync driver (migration/CLI use) |
| pgvector | PostgreSQL License | Vector similarity extension |
| PostgreSQL 16 | PostgreSQL License | Relational database |
| Valkey 8 | BSD-3-Clause | Open-source Redis-compatible broker/cache |
| Celery | BSD-3-Clause | Background task queue |
| structlog | MIT / Apache-2.0 | Structured JSON logging |
| argon2-cffi | MIT | Argon2id password hashing |
| PyJWT | MIT | JWT signing/verification |
| React / React Router / Vite | MIT | Frontend framework & bundler |
| Tailwind CSS v4 | MIT | CSS utility framework |
| Tesseract OCR | Apache-2.0 | Local OCR (English pack in worker image) |
| Poppler (`poppler-utils`) | GPL-2 or GPL-3 | Local PDF page rendering with `pdftoppm`. Debian package notices are included at `/usr/share/doc/poppler-utils/copyright`. |
| python-docx *(Phase 3)* | MIT | DOCX text extraction |
| pypdf | BSD-3-Clause | Local PDF upload validation |
| PyMuPDF *(Phase 3, planned)* | **AGPL-3.0** | Commercial closed-source redistribution requires a commercial Artifex license or switching to `pypdf`/`pdfplumber` (BSD/MIT). Acceptable for local/portfolio evaluation. |
| Sentence Transformers *(Phase 4, planned)* | Apache-2.0 | Individual embedding model weights have their own licenses; record exact model license before production use. |
| Ollama *(Phase 5, optional)* | MIT | Local LLM runner; verify each downloaded model's license (e.g., Llama Community License, Apache-2.0) before commercial use. |
