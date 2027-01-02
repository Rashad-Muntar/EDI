# API Reference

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

#### Backend logs

The API and Celery worker emit structured JSON to standard output. Pass a UUID in `X-Correlation-ID` to use the same searchable ID in the response, API logs, and queued work. For compatibility the API echoes legacy non-UUID values, while logs use their deterministic UUIDv5 representation with the standard OID namespace. Worker events also include a stable `job_id`, so automatic and manual retries can be followed across requests. Jobs published without an originating request use their job ID for correlation.

`http_request` records the route template, status, and duration in milliseconds. `ingestion_processing_finished` records the attempt, generation, duration, and outcome, with a controlled failure code where applicable. `question_answering_finished` measures the answer pipeline through citation verification. `question_retrieval` records the retrieval stage, and `question_generation` records the model call when it runs. Request timing also covers authentication and any history write. Reranking timing applies when a reranker is enabled.

Log events omit raw URLs, paths supplied by clients, credentials, filenames, source text, question and answer text, and exception messages or stack traces. Dependency diagnostics retain their logger, severity, operation, and error type where available.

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

- `POST /organizations/{org_id}/users/invitations` — Invite an email address with role `employee` (default) or `org_admin`. Sends an email with separate Accept and Reject links and returns `201` with the invitation ID, expiration and one-time token. The invitation expires after seven days. An email with an existing membership or a pending invitation in this organization returns `409`. If SMTP is unavailable, creation rolls back and returns `503` with `INVITATION_EMAIL_UNAVAILABLE`.
- `GET /organizations/{org_id}/users/invitations` — List invitations with `limit` and `offset`, including pending, accepted, rejected, revoked and expired status. The creation response is the only response containing a token.
- `DELETE /organizations/{org_id}/users/invitations/{invitation_id}` — Revoke a pending invitation. Returns `204` for successful or repeated revocation.
- `POST /organizations/{org_id}/users/invitations/preview` — Submit the token in the body to read the organization name, invited role, access terms, and whether the recipient already has an account. Preview has no effect on invitation status.
- `POST /organizations/{org_id}/users/invitations/accept` — Submit the token, password, and `terms_accepted: true` in the JSON request body. A new user supplies `full_name` and chooses a password of at least 10 characters. An existing user supplies their current password. Successful acceptance adds the assigned membership, consumes the token and returns `200`.
- `POST /organizations/{org_id}/users/invitations/reject` — Submit the token in the body to reject the invitation. Returns `204` and closes the invitation without creating an account or granting access.

Preview, acceptance and rejection return `404` for invalid, expired, closed or wrong-organization tokens. The email links open confirmation pages. Only explicit confirmation and valid input change invitation status.

### Document uploads

`POST /organizations/{org_id}/documents?filename=handbook.pdf` accepts one file as the request body. Send a Bearer access token for an active member of the organization. Use `application/pdf` for PDF or `application/vnd.openxmlformats-officedocument.wordprocessingml.document` for DOCX. The maximum is 25 MB (26,214,400 bytes).

```sh
curl --request POST \
  --header "Authorization: Bearer $ACCESS_TOKEN" \
  --header "Content-Type: application/pdf" \
  --data-binary @handbook.pdf \
  "http://localhost:8000/api/v1/organizations/$ORG_ID/documents?filename=handbook.pdf"
```

A successful upload returns `201` with `{"id":"<document UUID>","status":"uploaded"}` after saving the original to the private `document_storage` Docker volume and committing its metadata and extraction job to PostgreSQL. Uploads start with a private access policy. The upload response acknowledges storage, and the library and jobs API show subsequent processing status.

Unsupported types and mismatched extensions return `415`. Invalid filenames and malformed, unreadable, or empty documents return `422`. Files over the limit return `413`. DOCX archives are limited to 100 MiB when expanded, and package metadata XML parts are limited to 1 MiB each.

### Document library

- `GET /organizations/{org_id}/documents` lists accessible document metadata with `limit` and `offset`, newest first. Use `status` to filter by `uploaded`, `queued`, `processing`, `indexed`, `failed`, or `deleted`. The default list excludes deleted records.
- `GET /organizations/{org_id}/documents/{document_id}` returns metadata and the current status to the uploader, a member with an explicit read grant, or an organization admin. Deleted records return only identifiers and lifecycle timestamps/status to the uploader and organization admins.
- `GET /organizations/{org_id}/documents/{document_id}/download` streams the original as an attachment for the uploader or a member with an explicit read grant. A missing, inaccessible, or deleted document returns `404`.
- `DELETE /organizations/{org_id}/documents/{document_id}` is available to the uploader and organization admins in the owning organization. Successful or repeated deletion returns `204`. Deletion blocks new downloads and clears the file metadata before removing the original from the volume. If removal fails, the document stays deleted and the endpoint returns `503`. Repeating the delete retries the file cleanup.

#### Retention and deletion

Originals are retained until authorized deletion. A deleted record retains the document, organization and uploader IDs, the upload and deletion timestamps, and the deleted status. The deletion audit event identifies the actor. File metadata is cleared on deletion, and the internal storage reference is cleared after the file has been removed. Deleted records and deletion audit events have no automatic expiry in this milestone.

Deletion removes the ingestion job, extracted text, chunks, and embeddings in the same transaction that revokes access. It also hides saved responses that depend on the deleted document. The owner's question remains in conversation history.

### Document permissions

An active Organization Admin of the owning organization can manage individual read grants. Only active members can receive grants. The uploader retains ownership access. Organization admins retain their metadata and deletion access, and require an explicit grant to download another member's original.

- `GET /organizations/{org_id}/documents/{document_id}/permissions` lists explicit grants as `user_ids` with `total`, `limit`, and `offset`.
- `PUT /organizations/{org_id}/documents/{document_id}/permissions/{user_id}` grants read access. Returns `204` for an existing or newly added grant.
- `DELETE /organizations/{org_id}/documents/{document_id}/permissions/{user_id}` revokes read access. Returns `204` when the member's grant is absent or successfully revoked.

Changes to uploader ownership return `409`. Documents and recipient IDs outside the organization return `404`. A grant covers library visibility, metadata, and the original download. Grants are checked on each request, so revocation takes effect with an existing token. Grants require an active membership and are cleared when the document is deleted. Changes are audit logged. Future retrieval and citation paths must enforce the same content-access policy before returning document evidence.

### Ingestion and indexing jobs

The Celery worker reads originals from the shared Docker volume. It extracts native PDF text and text from the main Word document in DOCX files. PDF pages with images and fewer than 20 alphanumeric characters in their native text are eligible for English OCR. Poppler renders one page at a time and Tesseract recognizes the rendered text. Native and recognized text keep their original PDF page numbers. Blank pages without images keep an empty page record. A document with no usable text fails with `NO_EXTRACTABLE_TEXT`.

Jobs expose `queued`, `processing`, `succeeded`, and `failed`. The worker creates ordered, overlapping token chunks within each extracted page or DOCX text block. Chunk offsets are zero-based character ranges into the source text. PostgreSQL stores chunks and their 384-dimensional vectors, with indexes for cosine similarity and English full-text search. The worker marks the document `indexed` only after committing the source text, chunks, and vectors.

The index uses the CPU-only Sentence Transformers model `sentence-transformers/all-MiniLM-L6-v2` at revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. The database and worker reject incompatible vectors or model metadata. The Docker build caches the approved weights so worker inference runs locally. For local development without Docker, warm the model cache once with `uv run python -c "from app.modules.ingestion.indexing import get_embedding_provider; get_embedding_provider(download=True)"`. Set `CHUNK_SIZE_TOKENS` and `CHUNK_OVERLAP_TOKENS` to change chunking. Defaults are 192 tokens with 32 tokens of overlap.

Only active Organization Admins of the owning organization can use the job endpoints.

- `GET /organizations/{org_id}/ingestion/jobs` lists jobs with `status`, `limit`, and `offset`.
- `GET /organizations/{org_id}/ingestion/jobs/{job_id}` returns status, attempts, retry eligibility, and a safe failure code and message.
- `POST /organizations/{org_id}/ingestion/jobs` with `{"document_id":"<document UUID>"}` queues an existing upload that predates ingestion. It returns the job ID with `202`. A repeated request returns the existing job ID.
- `POST /organizations/{org_id}/ingestion/jobs/{job_id}/retry` records and requeues an eligible failure. It returns `202` when dispatched, `409` when the job is ineligible, and `503` when the broker is unavailable.
- `POST /organizations/{org_id}/ingestion/jobs/{job_id}/reprocess` requeues a completed job, including jobs completed before indexing was introduced. Prior chunks and vectors are removed when the new run is queued. It uses the same response codes as retry.

Transient original-file failures receive at most three attempts per run. A failed broker handoff or an interrupted job can be retried. Unconfirmed handoffs are eligible after one minute, confirmed queued jobs after fifteen minutes without a claim, and interrupted worker claims after 150 seconds. OCR tool unavailability, recognition errors, page timeouts, and embedding runtime or profile errors are eligible for an admin retry. Failed jobs recorded with `OCR_REQUIRED` before OCR was available can also be retried. A page that cannot be rendered returns `OCR_RENDER_FAILED`. Worker responses omit tool output, recognized text, and storage paths. A failed run preserves the original and leaves the document outside the index.

### Document search

`POST /organizations/{org_id}/search` accepts a JSON body such as `{"query":"What does the policy cover after a hailstorm?","mode":"hybrid","limit":10}`. The default mode is `hybrid`. `keyword` uses English full-text search and supports quoted phrases and `OR`. `semantic` ranks passages by cosine distance to a local query embedding. `hybrid` combines the keyword and semantic rankings using reciprocal rank fusion. The result limit defaults to 10 and accepts 1–50. Queries accept up to 1,024 characters. Semantic and hybrid queries also observe the pinned model's 256-token limit, including special tokens.

The response contains `items` in relevance order. Each result includes `document_id`, `filename`, `chunk_position`, `source_position`, `page_number`, `source_start`, `source_end`, and `passage`. `page_number` is null when the source has no page number. Offsets are zero-based character ranges with an exclusive end. A search with no matches returns an empty `items` array.

An active organization member can search indexed documents they uploaded or currently have explicit read access to. Organization admin access to metadata does not grant access to search passages. Revocation applies to the next search with the same session. A request for an organization outside the caller's memberships returns `404`.

An invalid query returns `422`. A local embedding problem returns `503` with `SEARCH_EMBEDDING_UNAVAILABLE`. An unavailable database search index returns `503` with `SEARCH_INDEX_UNAVAILABLE`. Keyword mode works without the embedding runtime.

To run the search integration checks, set `EDI_SEARCH_TEST_DATABASE_URL` to an isolated PostgreSQL test database migrated to Alembic `head`, make the pinned model available in the local cache, and run `uv run pytest tests/integration/test_search_api.py`.

### Grounded questions

`POST /organizations/{org_id}/questions` accepts `{"question":"What is the roof damage deductible?"}`. Questions can use up to 512 characters and must fit the search embedding model's token limit. The API runs hybrid search against indexed content the caller can read. It sends a bounded set of numbered excerpts to local Ollama with `llama3.2:3b` and resolves the model's selected IDs to exact source text. It checks current permissions and source content again before responding.

The response has `status`, `answer_type`, `answer`, and `citations`. An `answered` response uses `answer_type: "ai_selected_evidence"`. The model selects the evidence, and the answer consists of verified verbatim quotes. Each citation identifies the document, filename, chunk, source position, and page number when available. Its `source_start` and `source_end` are zero-based offsets into the extracted source with an exclusive end. DOCX text without pagination has `page_number: null`.

If current evidence is insufficient or the model's selections fail verification, the endpoint returns `200` with `status: "insufficient_evidence"` and an empty `citations` array. An unavailable Ollama service or model returns `503` with `ANSWER_MODEL_UNAVAILABLE`. Question requests do not create a conversation record.

For a local Ollama install, run `ollama pull llama3.2:3b` and point `OLLAMA_BASE_URL` to the running server. With the existing Compose `llm` profile, run `docker compose --profile llm up -d ollama` and then `docker compose --profile llm exec ollama ollama pull llama3.2:3b`. The example configuration already points the API container to the Compose service.

To run the question integration checks, use the isolated PostgreSQL database and embedding cache described under document search. Set `EDI_TEST_OLLAMA_URL` to the running local Ollama URL to include the real-model test, then run `uv run pytest tests/integration/test_knowledge_api.py`.

### Conversation history

- `POST /organizations/{org_id}/conversations` creates a private conversation and returns its `id` and `created_at` with `201`.
- `GET /organizations/{org_id}/conversations` lists conversations owned by the caller in that organization, newest first.
- `POST /organizations/{org_id}/conversations/{conversation_id}/questions` accepts the same `question` body as the standalone question endpoint and saves a turn. It returns the turn `id`, `question`, `created_at`, and `response` with `201`. Each question uses fresh retrieval.
- `GET /organizations/{org_id}/conversations/{conversation_id}` returns the conversation ID, creation time, and saved turns in `items`, newest first. Both list endpoints take `limit` (default 20, maximum 50) and `offset` (default 0).

History has no automatic expiry. Only the owner can view or append to a conversation, and they must still be an active member of its organization. A guessed conversation ID, including one from a different organization the caller belongs to, returns `404`.

Saved responses retain evidence references and a snapshot fingerprint. History reconstructs quoted text only from currently readable chunks that match those references. If any source used for an answer is revoked, deleted, or changed, the turn still returns the question and `response: null`, with no answer text or citations. A new grant can restore a response when all sources still match. A saved abstention retains its `insufficient_evidence` response.

Run `uv run pytest tests/integration/test_conversation_history.py` with the PostgreSQL test database and embedding cache described under document search.

### Evaluation benchmarks

Only active Platform Super Admins can view the dataset, start runs, or read results for an active organization. Organization Admin and Employee accounts receive `403`. Select the organization in the platform organization list before opening its dashboard. Run IDs remain scoped to the requested organization. A run ID from another organization returns `404`. The worker evaluates the synthetic corpus with an isolated, temporary organization membership.

- `GET /organizations/{org_id}/evaluations/dataset` shows the version, fingerprint, synthetic documents, and labeled questions. It identifies a representative sample for the project owner to review. Human review is tracked as pending until performed outside the API.
- `GET /organizations/{org_id}/evaluations/playground` returns ten example question strings from the synthetic evaluation corpus.
- `POST /organizations/{org_id}/evaluations/playground` accepts `{"question":"Which structure gets storm protection under the Alder policy?"}`. It returns `chunks` in retrieval order with 1-based `rank`, chunk position and source offsets, and `response` with the grounded answer and citations or insufficient-evidence status. It uses the existing hybrid retrieval limit of four. Sources are temporary synthetic records, so the response includes source text and positions for inspection. The endpoint creates no persistent conversation or benchmark run.

- `POST /organizations/{org_id}/evaluations/runs` accepts `{"cutoffs":[1,2,4]}` and returns a run `id` with `202`. Omit `cutoffs` to use the default. Cutoffs must be distinct and between 1 and 4. The existing Celery worker runs both chunking strategies one question at a time. A second active run in the same organization returns `409`.
- `GET /organizations/{org_id}/evaluations/runs` lists runs newest first with `limit` (default 20, maximum 50) and `offset` (default 0).
- `GET /organizations/{org_id}/evaluations/runs/{run_id}` returns pinned versions, per-strategy summaries, and each of the 200 case records. Failed and pending cases remain visible. A run with a recorded result for every case can still report individual failures. If no cases succeed, the run is marked failed.

For a baseline, record the `192-32` strategy from a completed run with the default chunk configuration. The report contains per-question elapsed times and per-strategy p50 and p95 in milliseconds for the full question, retrieval, query embedding, retrieval database work, answer stage, evidence preparation, and the generation call. The retrieval total includes embedding and database work. The answer stage includes evidence preparation, generation when called, and the final citation checks. The full question time excludes synthetic corpus indexing and evaluation scoring. Substage timings are omitted when that stage is skipped, and summary fields with no samples are null. Older runs retain the measurements they originally collected.

Compare retrieval p95 and end-to-end p95 separately alongside recall, answer correctness, citation validity, and correct abstention. Record provider, model, dataset fingerprint, and hardware with the result. This benchmark runs one question at a time without a separate warmup and uses pre-extracted synthetic text. It does not measure file upload or OCR throughput, and its hybrid retrieval timings do not establish the SRS search target under a different corpus or load.

Set `GEMINI_API_KEY` in the backend environment to enable playground generation through `gemini-3.5-flash-lite`. The backend sends the question and authorized synthetic excerpts to Gemini. A missing key returns `503 PLAYGROUND_GEMINI_NOT_CONFIGURED`. A provider failure returns `503 PLAYGROUND_GEMINI_UNAVAILABLE`. Question answering, conversation turns, and benchmark comparisons continue to use Ollama.

Regenerate the checked-in synthetic playground index with `python -m app.modules.evaluation.playground` when the synthetic dataset, selected chunking strategy, or approved embedding profile changes. Use the existing local embedding model.

`synthetic-insurance-v1` contains 20 one-page synthetic documents and 100 labeled questions. Both `192-32` and `96-16` use the same questions, corpus, permission policy, MiniLM model, and Ollama `llama3.2:3b`. Two documents are deliberately inaccessible to the benchmark actor. Each corpus is indexed in a rollback-only PostgreSQL transaction, and benchmark retrieval is restricted to its synthetic document IDs. Neither strategy adds documents to the tenant's library or modifies its index. Exact content and run settings are recorded through the dataset fingerprint, configuration version, and model revisions. The comparison reports the Ollama model digest and quantization when available.

A ground-truth label is a known passage on a named synthetic page. Precision divides relevant retrieved chunks by the number returned in the top K. Recall divides distinct ground-truth passages found by the number labeled. Overlapping chunks do not raise recall through duplicate matches. Queries with no positive labels are excluded from precision and recall averages and included in abstention and authorization checks. Correctness uses exact labeled answer points with valid citations. Faithfulness checks that every returned quote matches its retrieved passage and that the response consists of those quotes. These automated checks do not replace the owner's review of semantic correctness and completeness.

Per-case results include wall-clock retrieval and answer-stage times, end-to-end latency, worker CPU time, available Ollama token counts and runtime, and an estimated provider charge. Summary latency uses median and nearest-rank p95. Ollama model memory is reported when available. The local provider charge is USD 0 per question. Hardware and electricity are excluded, and unavailable measurements are reported as null. Local runner CPU time excludes the Ollama server process.

Run `uv run pytest tests/unit/test_evaluation_metrics.py tests/integration/test_evaluation_api.py` with the PostgreSQL test database and embedding cache described under document search. Set `EDI_TEST_OLLAMA_URL` to include a live comparison on a small subset. Set `EDI_FULL_EVALUATION=1` as well to run all 100 questions against both strategies with Ollama. The full comparison is CPU-intensive and runs sequentially.
