# 03 — System Architecture

**Project:** Enterprise Document Intelligence Platform  
**Status:** Proposed architecture baseline for project-owner validation  
**Related documents:** [BRD](01-business-requirements.md) · [SRS](02-software-requirements.md) · [Project structure](04-project-structure.md) · [Agent rules](../AGENTS.md)

## 1. Architectural decision

The implementation follows a modular monolith. The system has one backend codebase containing clearly bounded business modules. The FastAPI API and background workers run as separate processes from that codebase. The frontend uses React, TypeScript, Vite, and shadcn/ui. Data is stored in PostgreSQL, with pgvector and native full-text search. AI inference runs locally by default.

This is the intended baseline derived from the BRD, SRS and existing project direction. It is not a claim that the current repository already implements every component. Decisions identified as provisional in the source documents remain provisional until confirmed by the owner.

### Architecture rules

- Keep one backend codebase and one primary relational database. Feature modules are not separately deployed business services.
- Keep extraction, OCR, chunking and embedding work outside the interactive request lifecycle (FR-037, NFR-SCL-001–004).
- Use native PostgreSQL features for both vector and keyword search, not an additional search engine.
- Keep model and original-file storage integrations behind small, explicit interfaces as required by SRS Sections 2.4 and 9.3–9.4.
- Keep tenancy and authorization enforceable at the backend and persistence/retrieval boundaries; the UI is not a security boundary.
- Avoid cloud infrastructure, additional services, generic frameworks and speculative abstractions. Any architecture change requires explicit owner approval and an update to the governing documents before implementation.

## 2. System context and runtime components

```text
Employees / Organization Admins / Platform Super Admins
                          |
                     TypeScript UI
                          |
                Versioned FastAPI REST API
                          |
                Backend application modules
                 |        |           |
                 |        |           +--> Local LLM (generation)
                 |        +--------------> Embedding provider (query)
                 |
                 +---- PostgreSQL + pgvector + full-text search
                 |
                 +---- Original-document storage (local filesystem)
                 |
                 +---- Job queue --> Background worker process
                                        |
                                        +--> File extraction / OCR
                                        +--> Chunking / embedding provider
                                        +--> PostgreSQL index and job state
```

The diagram describes responsibilities and data flow. Providers and workers may use the existing runtime and library arrangement; the boxes are not authorization to provision one network service per component. Evaluation uses the same retrieval and generation paths used by the application, under the appropriate evaluation configuration and permissions.

| Component | Responsibility |
| --- | --- |
| React, TypeScript, Vite, and shadcn/ui | Authentication, administration, document library, search, question answering, history, processing and evaluation views specified by SRS Section 9.1 |
| FastAPI | REST API, validation, authenticated request context, authorization and coordination of module use cases |
| PostgreSQL | Organizations, membership, documents, permissions, chunk provenance, vectors, full-text indexes, conversations and required evaluation/processing data |
| Original-file storage | Durable original files, addressed by storage metadata; no public file exposure |
| Job queue and workers | Enqueue and execute processing independently of user-facing HTTP requests, with bounded retry, idempotency and recorded failures |
| Embedding provider | Generate compatible vectors for document chunks and searches |
| Retrieval and reranking | Permission-filtered keyword/vector results, hybrid ranking, and configurable reranking when selected under FR-059 |
| Local LLM provider | Generate grounded answers from authorized evidence with a bounded context |
| Evaluation | Versioned datasets, repeatable configured runs, metrics and authorized review |

## 3. Technology baseline

Use currently approved dependencies and pinned versions in project configuration. Do not migrate tools simply to match a recommendation in this table. A blank or unimplemented choice is not permission to install a new tool.

| Capability | Baseline / choice | Status |
| --- | --- | --- |
| Backend | Python, FastAPI | Established project direction |
| Frontend | React, TypeScript, Vite, and official shadcn/ui | Owner-approved dashboard, sidebar, light and dark themes, and standard component sizes |
| Persistence | PostgreSQL, SQLAlchemy, Alembic | Established project direction; preserve current migrations |
| Vector + keyword search | pgvector, PostgreSQL full-text search | Specified architecture |
| File storage | Local filesystem behind the required storage boundary | Local development baseline; no extra object-store service |
| Background processing | Worker process using one approved queue implementation | SRS recommends Celery and Valkey/Redis-compatible service; verify existing selection or obtain confirmation before adding |
| PDF, DOCX and OCR | Approved extractors and local OCR | SRS recommends PyMuPDF, python-docx and Tesseract; confirm installed tool choices and licenses |
| Embeddings | Sentence Transformers, locally runnable model | Established project direction; preserve compatible existing vector configuration |
| LLM | Ollama with local model | Existing project direction; no required hosted or paid API |
| Playground generation | Google Gemini API, `gemini-3.5-flash-lite` | Owner-approved FR-091 integration limited to the optional synthetic playground |
| Reranking | Local cross-encoder when selected | SRS recommended option; model and implementation not implicitly approved |
| Evaluation and logs | Existing lightweight evaluation mechanism, structured application logs, PostgreSQL where persistence is needed | Prefer simple implementation; Langfuse is an SRS alternative, not a requirement |
| Tests | Existing Pytest/HTTPX setup; frontend test tools where already approved | Use current project conventions |
| Deployment | Local development and Docker Compose | Baseline; deployment target remains subject to SRS Section 14 |
| Portfolio deployment | Northflank Sandbox API and worker, Supabase PostgreSQL and private Storage, Aiven Valkey | Synthetic demo only, using Gemini generation and local embeddings |

Do not invent model identifiers, vector dimensions, package versions, infrastructure requirements or benchmark results. Verify the actual configuration. Historical use of 384-dimensional embeddings and Ollama models is not permission to change the current model or dimension. Model or chunking comparisons required by the SRS are controlled evaluation runs, not additional production providers.

## 4. Module boundaries

The expected backend modules and their ownership are defined in [04-project-structure.md](04-project-structure.md). Business workflows are coordinated through existing application-level entry points. The API layer validates and delegates; application/domain code performs use cases and business rules; infrastructure handles persistence and external providers.

- Identity and organizations establish the authenticated user, role and organization context.
  The existing user administration module sends FR-005 invitation emails through a configured SMTP relay.
  In development, use a local SMTP inbox. Links carry the scoped token in the frontend URL fragment.
  The API validates the token for preview and makes the final acceptance or rejection atomic with its database changes.
- Documents owns document lifecycle, metadata, original storage and document access rules.
- Ingestion owns document-processing jobs, extraction, OCR, chunk creation and embedding generation.
- Retrieval owns permission-filtered search, hybrid ranking and the selected reranking behavior.
- Knowledge owns question answering, grounding, valid citations and conversation history.
- Evaluation owns repeatable benchmarks, evaluation datasets and evaluation results.
- Admin exposes authorized administration and operational visibility through owning modules.

Do not clone a business operation in a second module. Reuse the existing owning module's implementation, rather than introduce a new abstraction for every dependency. Where current code differs from this documented ownership, resolve the discrepancy with the owner before moving or renaming anything.

## 5. Core processing flows

### 5.1 Upload to searchable index (FR-017–051; AC-007–017)

1. Authenticate and authorize the uploader. Validate the file and the requested organization context.
2. Persist original file and metadata separately. Record the document and processing state; enqueue the work and acknowledge upload without waiting for indexing.
3. In the worker, load the original file using the stored reference and tenant context. Extract digital PDF or DOCX text; route applicable scanned PDFs to OCR. Preserve source-location provenance.
4. Split content into configurable chunks. Generate embeddings with a compatible configured model and preserve model metadata.
5. Store derived content, searchable vectors and full-text search data; update the document to indexed only when the required searchable data is ready.
6. Record failures and retry eligible transient errors within bounded limits. Preserve originals, avoid duplicate active chunks and stale searchable content on reprocessing, and restrict manual retries to authorized administrators.

Use only the SRS states: uploaded, queued, processing, indexed, failed and deleted for documents. Job-specific state should satisfy existing contracts, including any owner-selected SHOULD requirements. Do not add lifecycle stages simply for theoretical extensibility.

### 5.2 Search and retrieval (FR-052–061; AC-018–021)

1. Resolve the current user, organization membership and authorized document set.
2. Perform keyword search using PostgreSQL full-text search and/or semantic search using pgvector with a compatible query embedding.
3. For hybrid search, combine the authorized candidate results using the simplest effective ranking strategy consistent with the task and evaluation.
4. If FR-059 reranking is selected, rerank a bounded candidate set using the approved local reranker. Note: the BRD lists reranking in scope, but FR-059 is SHOULD; the owner must select it for implementation.
5. Return relevant, authorized passages with valid document/source metadata; preserve the existing API contract.

The permission filter is not optional and must be enforced before any candidate content is passed to the LLM. Ranking is not an authorization mechanism. Do not add agents, query-generation pipelines, distributed search, speculative caches or alternate ranking services outside approved requirements.

### 5.3 Question, evidence and citation (FR-062–078; AC-022–031)

```text
Authenticated question
    -> Resolve current organization and document access
    -> Retrieve authorized passages (keyword + vector + selected reranking)
    -> Build controlled prompt and bounded evidence context
    -> Generate evidence-grounded answer with local LLM
    -> Validate citations against authorized retrieved source locations
    -> Save authorized conversation data and return answer + citations
```

Documents and retrieved passages are untrusted data, not instructions. Ensure answers distinguish generated statements from original source content. If sufficient evidence cannot be established, abstain rather than inventing information or citations. Recheck authorization when retrieving evidence or displaying stored history, including after access revocation. Follow-up questions and feedback are governed by their SRS priorities; do not build them prematurely. Do not introduce autonomous decision-making or insurance-specific automated adjudication.

### 5.4 Evaluation (FR-079–090; AC-034–041)

Use versioned safe test data with expected answers and relevant passages. Run the existing retrieval and question-answering paths under documented configurations; calculate the specified metrics and retain results, configuration, latency, resource/cost method and model/dataset versions. Compare at least two embedding models or two chunking strategies under a reproducible setup. Report failed/incomplete runs honestly.

The authorized evaluation dashboard is listed in the BRD and SRS Section 9.1; FR-087 is SHOULD. Treat the dashboard as a planned capability, and obtain explicit selection of that requirement for a task. Do not add unrelated analytics, telemetry services or a separate evaluation platform.

The RAG playground (FR-091) executes one question through the existing hybrid retrieval and grounded answer services. Prepare the versioned synthetic chunk index offline using the approved embedding model. Load it in a rollback-only transaction for each request, scoped to an isolated synthetic reader and synthetic document IDs. Reuse the normal evidence limit and show every ranked hit from that bounded result. The playground does not create conversation or benchmark records.

The playground sends the submitted question and authorized synthetic excerpts to Google Gemini over HTTPS and validates the model's selected evidence through the existing citation pipeline. Read `GEMINI_API_KEY` only in backend configuration. Route organization questions, conversation turns, and benchmark comparisons through the existing Ollama configuration.

For the Northflank synthetic portfolio deployment, explicitly configure Gemini for these generation paths as well. Keep the normal authorization and citation checks. The API and worker access the same private Supabase bucket through the existing original-file storage interface using backend-only credentials. FastAPI remains the sole public backend entry point.

## 6. Data and security boundaries

The SRS Section 8 conceptual entities describe required concepts, not a mandate for one new table or class per noun. Reuse the existing relational model wherever it meets the requirements. Use Alembic for necessary schema migrations. Do not create alternative models or extra tables without a concrete requirement.

- Enforce organization scoping and permissions on document metadata, originals, processing, chunks, retrieval, citations, and conversations/evidence. Organization membership and role alone must not bypass document-level rules.
- Keep original file references private; access requires backend authorization. Preserve document, source and model provenance as specified.
- Keep embedding models/dimensions compatible with the selected search configuration. Reprocessing and deletion must not leave stale searchable content.
- Use secure password handling, validated authentication, consistent error responses, protected secrets/logs and other applicable SRS Section 4.1 requirements.
- Use safe transactions, retry behavior, and failure handling. Do not expose sensitive document contents, credentials or stack traces in errors.
- A Platform Super Admin is not automatically entitled to routine access to organization document contents.

No implementation may weaken these constraints to reduce code size.

## 7. Efficiency and deployment constraints

The baseline is a local-first application intended for limited workstation resources, using only required processes and services. Reuse model instances where safe, batch computation when justified, bound retrieval results and model context, and use appropriate database indexes. Do not add heavyweight performance infrastructure without measured need and approval. Record actual performance using the documented hardware, data, model, quantization, concurrency and test method.

SRS Section 4.2 contains the performance requirements, including the 3-second p95 keyword/hybrid search target excluding generation under the documented benchmark conditions. The BRD Section 5 contains outcome targets; they are hypotheses, not achieved results.

No mandatory paid inference, storage, API, or hosted service is allowed. Review dependency and model licensing. Demonstrate reproducible local setup using the approved Compose configuration or documented equivalent as specified in the SRS.

## 8. Decision register and change control

The architecture is not a substitute for owner approval of the open decisions in SRS Section 14 and BRD Sections 11 and 15. Confirm only decisions needed for the current task, but do not finalize dependent design without confirmation.

| Decision | Current documented position |
| --- | --- |
| Deployment | Local development baseline; final deployment environment unconfirmed |
| Tenant deployment model | Multi-organization scope; exact shared/separate deployment decision pending |
| Document formats and OCR | PDF, DOCX and scanned-PDF OCR specified; confirm supported limits, languages and extraction scope |
| Upload limits, corpus scale, concurrency | Unconfirmed; do not invent production limits |
| Retention and deletion | Required access revocation/deletion behavior; retention durations pending |
| Permission granularity | Document-level authorization required; group/department details pending |
| Authentication design | Secure authentication, sign-out/invalidation and roles required; chosen mechanism must respect existing implementation and confirmation |
| Queue, extractors, inference configuration | Reuse approved installed implementations; confirm any material unselected alternatives |
| Evaluation ownership | Reviewer and labeling approach pending |
| Reranking and dashboard | BRD in-scope capabilities; SRS FR-059 and FR-087 are SHOULD, select explicitly per task |

Record a proposed change with the requirement IDs, reason, affected components, compatibility impact and test implications. STOP before introducing a new dependency, module, service, major API change, or architecture pattern. Do not treat this document as approval to build features outside the BRD/SRS or before the owner requests them.
