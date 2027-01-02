# 04 — Project Structure and Module Boundaries

**Project:** Enterprise Document Intelligence Platform  
**Status:** Reference layout based on the previously specified modular-monolith structure; verify against the current repository and obtain owner confirmation for any mismatch.  
**Related documents:** [BRD](01-business-requirements.md) · [SRS](02-software-requirements.md) · [Architecture](03-system-architecture.md) · [Agent rules](../AGENTS.md)

## 1. Structure lock

The project uses the existing modular-monolith layout. The eight business modules and their names are the intended boundary. Do not introduce a competing layout, rename modules, move working files, or scaffold unused directories.

This document defines the intended logical structure rather than claiming to be a verified filesystem inventory. Inspect the repository before making changes. Existing actual paths may differ for tests, frontend, migrations or shared infrastructure. Preserve those names and paths until the owner explicitly approves a correction. The reference tree is not permission to create every listed file or folder if it is absent.

## 2. Repository reference tree

```text
enterprise-document-intelligence/      # repository root (use actual root name)
├── AGENTS.md                         # mandatory implementation contract
├── docs/
│   ├── 01-business-requirements.md
│   ├── 02-software-requirements.md
│   ├── 03-system-architecture.md
│   └── 04-project-structure.md
├── src/
│   └── edi/
│       ├── main.py                  # existing FastAPI application entry point
│       ├── bootstrap.py             # composition, if present/approved
│       ├── modules/
│       │   ├── identity/
│       │   ├── organizations/
│       │   ├── documents/
│       │   ├── ingestion/
│       │   ├── retrieval/
│       │   ├── knowledge/
│       │   ├── evaluation/
│       │   └── admin/
│       └── infrastructure/         # existing shared technical infrastructure
└── [existing test, frontend, migration and configuration paths]
```

Keep actual test directory naming, Alembic migration/configuration location, frontend root, dependency files, Docker Compose files and other working repository conventions. Do not create new top-level folders, additional packages or alternate test suites to match a generic example. The previously specified backend had a `bootstrap.py` composition entry point, but its existence is not verified; do not add a second composition root unless the owner confirms it is required.

## 3. Standard business-module layout

The following is the project’s previously specified module shape. Apply the existing shape to the owning module and add a file only when the selected requirement warrants it.

```text
src/edi/modules/<existing-module>/
├── api/                  # FastAPI routers and request/response schemas
├── application/          # use cases and orchestration
├── domain/               # business rules and domain types where needed
├── infrastructure/       # concrete persistence and external integration
└── module.py             # existing module registration/composition, if used
```

Do not build empty layers just for symmetry. Do not require a separate class, file, interface, DTO, mapper or repository for every function, endpoint or entity. Use existing files when the responsibility fits. Never create a duplicate directory tree such as a second set of global controllers/services/repositories alongside the feature modules.

## 4. Business module ownership

| Existing module | Owns | Relevant SRS requirements |
| --- | --- | --- |
| `identity` | Authentication, sign-out/invalidation, identity and role/membership access context | FR-001–008 (coordinate organization management with `organizations`) |
| `organizations` | Organization management, organization membership and authorized user administration within organization scope | FR-003–006, FR-009–016 in coordination with `identity`, `documents` |
| `documents` | Document lifecycle, user-facing upload/download/list/delete, original storage, metadata, access policies and permissions | FR-009–027 |
| `ingestion` | Queued processing, jobs/retries, extraction, OCR, chunking, embeddings and indexing | FR-028–051 |
| `retrieval` | Authorized keyword, semantic and hybrid retrieval; ranking and owner-selected reranking | FR-052–061 |
| `knowledge` | Evidence context, answer generation, citations and conversations/history | FR-062–078 |
| `evaluation` | Evaluation dataset, benchmark runs, metrics, model/chunking comparison, retained results, and the synthetic RAG playground | FR-079–088, FR-091 |
| `admin` | Authorized platform/organization operational views, monitoring and permitted administration; delegates to responsible modules | FR-005, FR-042, FR-087–090; related access and reporting rules |

These ownership boundaries guide placement and prevent duplicate logic. They do not change any SRS priority or authorize an implementation task. Some requirements span multiple modules. Preserve existing working ownership and use explicit coordination instead of automatically moving models or services to a new location. In particular, do not create a new `generation`, `rag`, `chat` or `conversations` business module when the existing `knowledge` module can own the required behavior.

## 5. Dependency and placement rules

- **API:** routing, request/response validation, authenticated context and delegation. Do not perform extraction, embedding, heavy ranking or direct cross-module database writes in a route handler.
- **Application:** the minimum use-case coordination necessary to implement business behavior; use concrete functions/classes where appropriate. Use existing provider/repository boundaries without redundant wrappers.
- **Domain:** focused business rules and types that have an actual need. Do not add generic base entities, abstract services, event frameworks or duplicate persistence models merely to imitate an architectural pattern.
- **Infrastructure:** SQLAlchemy persistence, file storage, extraction, queue integration and AI providers in the existing owning paths. Keep common database configuration and similarly genuinely shared technical resources in existing shared infrastructure.
- **Composition:** the existing entry point/module-registration mechanism wires the needed dependencies. Do not invent an additional service locator or dependency injection framework.
- **Cross-module:** use explicit existing owning-module application entry points or established contracts; do not import unrelated module internals or create circular dependencies. Keep document-permission enforcement consistent across uploads, search, citations, downloads and history.
- **Frontend:** use the existing frontend repository with React, TypeScript, Vite, and official shadcn/ui components. Implement only screens and interactions described in the SRS. Do not add a second frontend framework, generic design system or speculative global state infrastructure.
- **Migrations:** use the existing Alembic setup. Add migrations only to meet the selected requirement; keep existing data intact and never rewrite deployed migration history without approval.
- **Tests:** follow the current test layout and naming conventions. Put unit, integration, API/security, end-to-end and evaluation tests in the appropriate existing locations. Do not add a parallel test runner or duplicate production code in tests.
- **Configuration:** use existing settings and dependency configuration. Do not hardcode secrets, create alternate config systems, or add speculative feature flags.

## 6. File and module creation gate

Before creating a file, ask whether a relevant existing file in the owning module can handle the required change cleanly. If not, create the smallest necessary file in the appropriate existing directory. New files must have a concrete responsibility traceable to the selected task.

The following require explicit owner approval:

- New top-level directory, business module or architecture layer.
- New cross-cutting framework, shared generic utility subsystem or separately deployed service.
- Renaming, relocating or reorganizing working modules or layers.
- Breaking API/schema changes or data-destructive migrations.
- A new dependency or provider.
- Any change to the documented structure or module ownership.

If current code already violates the intended layout, report the discrepancy. Do not delete, migrate or rewrite existing functionality to normalize the repository unless the owner specifically requests that task.

## 7. Completion checklist

For every implementation diff, confirm:

- [ ] Every changed file belongs to the requested task and appropriate existing module.
- [ ] No duplicate module, redundant abstraction or new architecture layer was introduced.
- [ ] No unneeded scaffolding, empty package, placeholder behavior or unused code exists.
- [ ] Public API and existing behavior remain compatible unless the owner approved a change.
- [ ] The real functionality and relevant security/failure paths have tests.
- [ ] The changes meet the applicable SRS requirements and acceptance criteria.
- [ ] Relevant checks pass and the Git workflow in the root agent contract is complete.

If any check fails, correct the task-local issue or STOP for owner confirmation. Minimal structure is not an excuse to weaken functionality, security or maintainability.
