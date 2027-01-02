# 02 --- Software Requirements Specification (SRS)

**Project:** Enterprise Document Intelligence Platform\
**Document type:** Software Requirements Specification\
**Version:** 1.0\
**Status:** Draft for validation\
**Prepared for:** Fictional enterprise insurance client\
**Date:** 2 December 2026

------------------------------------------------------------------------

## 1. Introduction

### 1.1 Purpose

This document defines the functional requirements, non-functional
requirements, use cases, business rules, and acceptance criteria for the
Enterprise Document Intelligence Platform.

It is intended to guide architecture, implementation, testing, and
evaluation. It should be read alongside `01-business-requirements.md`.

### 1.2 Product scope

The product is a multi-organization document intelligence application.
Authorized users can upload documents, search their contents, ask
questions, and inspect source citations. Administrators can manage
access, monitor processing, and review evaluation results.

The platform is an information-retrieval and decision-support tool. It
does not replace professional judgment or make binding insurance
decisions.

### 1.3 Requirement language

-   **MUST:** Required for the initial release.
-   **SHOULD:** Strongly recommended; may be deferred with a documented
    reason.
-   **MAY:** Optional capability.
-   **TBD:** Requires a decision or validation.

### 1.4 Initial operating assumptions

The following are provisional design assumptions, not confirmed client
decisions:

-   Multi-tenant deployment.
-   Local-first development and demonstration.
-   Digital PDFs, scanned PDFs, and DOCX support.
-   Open-source components and local AI inference by default.
-   No required paid API or hosted service.
-   Initial deployment on a single server or developer workstation, with
    a path to scale.

The project owner must confirm these assumptions before architecture is
finalized.

## 2. Overall Description

### 2.1 Product perspective

The platform consists of:

1.  FastAPI backend.
2.  Authentication and authorization services.
3.  Document upload and storage.
4.  Background document-processing workers.
5.  Text extraction and OCR.
6.  Chunking and embedding generation.
7.  PostgreSQL database with pgvector.
8.  Hybrid retrieval and reranking.
9. Local LLM inference service.
10. Conversation and citation services.
11. Evaluation and observability capabilities.

The implementation should begin as a modular application with clear
internal boundaries. Separate deployable microservices are not required
for the first release.

### 2.2 User classes

  -----------------------------------------------------------------------
  User class                          Description
  ----------------------------------- -----------------------------------
  Platform Super Admin                Creates and manages organizations
                                      and platform configuration

  Organization Admin                  Manages users, document access, and
                                      organization-level settings

  Employee                            Uploads and searches documents and
                                      asks questions within assigned
                                      permissions
  -----------------------------------------------------------------------

### 2.3 Operating environment

The initial development and demonstration environment is expected to
use:

-   Windows 11 with WSL2 or Linux.
-   Docker and Docker Compose.
-   Python and FastAPI.
-   Node.js, TypeScript, and Vite.
-   PostgreSQL with pgvector.
-   Redis-compatible queue/cache service.
-   Locally hosted embedding and LLM models.

Exact versions must be pinned in project configuration and documented.

### 2.4 Design constraints

-   Core functionality must not depend on paid APIs.
-   Documents and derived data must be tenant-scoped.
-   The original file must remain distinguishable from extracted text
    and chunks.
-   Background processing must be retryable and observable.
-   AI answers must include evidence references when evidence is
    available.
-   Model providers must be replaceable through a defined application
    interface.
-   The application must remain testable without downloading or running
    a large model in every unit test.

## 3. Functional Requirements

### 3.1 Identity, authentication, and organizations

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  FR-001                  MUST                    The system shall allow
                                                  an authorized user to
                                                  sign in securely.

  FR-002                  MUST                    The system shall
                                                  support sign-out and
                                                  session/token
                                                  invalidation according
                                                  to the chosen
                                                  authentication design.

  FR-003                  MUST                    The system shall
                                                  identify the
                                                  organization or
                                                  organizations to which
                                                  a user belongs.

  FR-004                  MUST                    The system shall
                                                  enforce role-based
                                                  permissions for
                                                  Platform Super Admin,
                                                  Organization Admin, and
                                                  Employee.

  FR-005                  MUST                    The system shall allow
                                                  an Organization Admin
                                                  to invite, create,
                                                  deactivate, and manage
                                                  users within their
                                                  organization.

  FR-006                  MUST                    The system shall
                                                  prevent a user from
                                                  accessing organization
                                                  resources without valid
                                                  membership and
                                                  authorization.

  FR-007                  SHOULD                  The system should
                                                  support password reset
                                                  through a secure flow.

  FR-008                  SHOULD                  The system should
                                                  record
                                                  security-relevant
                                                  authentication and
                                                  administrative events.
  -----------------------------------------------------------------------

FR-005 also requires email invitations with separate Accept and Reject links.
Opening a link must leave the invitation pending. Acceptance requires explicit
agreement to the organization access terms before password setup. A new user
chooses a password, and an existing user verifies their current password.
Confirmed rejection closes the invitation without creating an account or
granting membership. Invitation tokens must be scoped to the organization,
expire, and become unusable when the invitation closes.

### 3.2 Organization and document access management

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  FR-009                  MUST                    Every document shall be
                                                  associated with exactly
                                                  one organization.

  FR-010                  MUST                    The system shall
                                                  support document-level
                                                  access rules.

  FR-011                  MUST                    An Organization Admin
                                                  shall be able to grant
                                                  and revoke access to
                                                  documents or document
                                                  groups.

  FR-012                  MUST                    The backend shall check
                                                  authorization before
                                                  returning document
                                                  metadata, content,
                                                  chunks, search results,
                                                  citations, or download
                                                  links.

  FR-013                  MUST                    Search and retrieval
                                                  shall filter by the
                                                  requesting user's
                                                  authorized document set
                                                  before content is
                                                  passed to the LLM.

  FR-014                  MUST                    Revoked access shall
                                                  take effect for
                                                  subsequent searches and
                                                  questions.

  FR-015                  MUST                    The system shall
                                                  prevent
                                                  cross-organization data
                                                  access, including
                                                  through guessed
                                                  identifiers.

  FR-016                  SHOULD                  The system should
                                                  support department or
                                                  group-based document
                                                  access.
  -----------------------------------------------------------------------

### 3.3 Document upload and management

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  FR-017                  MUST                    Authorized users shall
                                                  be able to upload PDF
                                                  and DOCX files.

  FR-018                  MUST                    The system shall
                                                  validate file type,
                                                  extension, size, and
                                                  basic file integrity.

  FR-019                  MUST                    The system shall reject
                                                  unsupported, malformed,
                                                  or disallowed files
                                                  with a useful error
                                                  message.

  FR-020                  MUST                    The system shall store
                                                  the original uploaded
                                                  file and its metadata.

  FR-021                  MUST                    The system shall
                                                  associate each uploaded
                                                  document with its
                                                  uploader, organization,
                                                  upload time, and access
                                                  policy.

  FR-022                  MUST                    The system shall expose
                                                  document processing
                                                  states: uploaded,
                                                  queued, processing,
                                                  indexed, failed, and
                                                  deleted.

  FR-023                  MUST                    Authorized users shall
                                                  be able to view
                                                  documents they are
                                                  permitted to access.

  FR-024                  MUST                    Authorized users shall
                                                  be able to delete a
                                                  document, subject to
                                                  the organization's
                                                  policy.

  FR-025                  SHOULD                  The system should
                                                  detect likely duplicate
                                                  uploads using a content
                                                  hash.

  FR-026                  SHOULD                  The system should
                                                  support document
                                                  metadata such as title,
                                                  category, department,
                                                  effective date, and
                                                  tags.

  FR-027                  SHOULD                  The system should
                                                  retain document
                                                  versions or at least
                                                  record replacement
                                                  history.
  -----------------------------------------------------------------------

### 3.4 Document extraction and OCR

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  FR-028                  MUST                    The system shall
                                                  extract text from
                                                  digital PDF files.

  FR-029                  MUST                    The system shall
                                                  extract text from DOCX
                                                  files.

  FR-030                  MUST                    The system shall detect
                                                  PDFs with little or no
                                                  extractable text and
                                                  route them to OCR where
                                                  appropriate.

  FR-031                  MUST                    The system shall
                                                  preserve page-level
                                                  provenance for PDF text
                                                  where technically
                                                  available.

  FR-032                  MUST                    The system shall record
                                                  extraction errors and
                                                  make failed documents
                                                  visible to authorized
                                                  users.

  FR-033                  MUST                    The system shall
                                                  preserve the
                                                  relationship between
                                                  extracted text and its
                                                  source document.

  FR-034                  SHOULD                  The system should
                                                  extract basic document
                                                  metadata such as page
                                                  count and title.

  FR-035                  SHOULD                  The system should
                                                  identify pages where
                                                  OCR confidence or
                                                  extraction quality is
                                                  low.

  FR-036                  MAY                     The system may extract
                                                  tables while preserving
                                                  a link to their source
                                                  page.
  -----------------------------------------------------------------------

### 3.5 Background processing

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  FR-037                  MUST                    Document extraction,
                                                  OCR, chunking, and
                                                  embedding generation
                                                  shall run outside the
                                                  normal user-facing
                                                  request lifecycle.

  FR-038                  MUST                    The system shall
                                                  enqueue
                                                  document-processing
                                                  jobs and expose their
                                                  status.

  FR-039                  MUST                    The system shall retry
                                                  eligible transient
                                                  failures using a
                                                  bounded retry policy.

  FR-040                  MUST                    Processing operations
                                                  shall be idempotent or
                                                  protected against
                                                  duplicate side effects.

  FR-041                  MUST                    The system shall record
                                                  job failure details
                                                  suitable for
                                                  troubleshooting without
                                                  exposing sensitive
                                                  content unnecessarily.

  FR-042                  MUST                    The system shall allow
                                                  an authorized
                                                  administrator to retry
                                                  a failed
                                                  document-processing
                                                  job.

  FR-043                  SHOULD                  The system should
                                                  support a dead-letter
                                                  or terminal-failure
                                                  state after retry
                                                  exhaustion.
  -----------------------------------------------------------------------

### 3.6 Chunking and embeddings

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  FR-044                  MUST                    The system shall split
                                                  extracted content into
                                                  configurable chunks.

  FR-045                  MUST                    Each chunk shall retain
                                                  document ID,
                                                  organization ID, page
                                                  or section provenance
                                                  where available, and
                                                  chunk order.

  FR-046                  MUST                    The system shall
                                                  support configurable
                                                  chunk size and overlap.

  FR-047                  MUST                    The system shall
                                                  generate embeddings for
                                                  chunks using a
                                                  configurable embedding
                                                  model.

  FR-048                  MUST                    The system shall store
                                                  embeddings and their
                                                  model/version metadata.

  FR-049                  MUST                    The system shall avoid
                                                  mixing vectors produced
                                                  by incompatible
                                                  embedding dimensions or
                                                  models in the same
                                                  search configuration.

  FR-050                  MUST                    Reprocessing a document
                                                  shall replace or
                                                  version its derived
                                                  chunks and embeddings
                                                  without leaving stale
                                                  searchable content.

  FR-051                  SHOULD                  The system should
                                                  support more than one
                                                  chunking strategy for
                                                  controlled evaluation.
  -----------------------------------------------------------------------

### 3.7 Search and retrieval

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  FR-052                  MUST                    Authorized users shall
                                                  be able to search using
                                                  keywords.

  FR-053                  MUST                    Authorized users shall
                                                  be able to search using
                                                  natural-language
                                                  queries.

  FR-054                  MUST                    The system shall
                                                  support semantic vector
                                                  search.

  FR-055                  MUST                    The system shall
                                                  support hybrid
                                                  retrieval that combines
                                                  keyword and vector
                                                  results.

  FR-056                  MUST                    Retrieval shall enforce
                                                  organization and
                                                  document permissions.

  FR-057                  MUST                    Search results shall
                                                  identify the source
                                                  document and relevant
                                                  passage.

  FR-058                  MUST                    Search results shall be
                                                  ordered by a relevance
                                                  score or ranking
                                                  strategy.

  FR-059                  SHOULD                  The system should
                                                  support a configurable
                                                  reranking stage.

  FR-060                  SHOULD                  Users should be able to
                                                  filter results by
                                                  available metadata such
                                                  as document type,
                                                  category, or date.

  FR-061                  SHOULD                  The system should
                                                  provide a useful
                                                  response when no
                                                  sufficiently relevant
                                                  result is found.
  -----------------------------------------------------------------------

### 3.8 Question answering and citations

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  FR-062                  MUST                    Authorized users shall
                                                  be able to ask
                                                  natural-language
                                                  questions about
                                                  documents they can
                                                  access.

  FR-063                  MUST                    The system shall
                                                  retrieve relevant
                                                  authorized passages
                                                  before generating an
                                                  answer.

  FR-064                  MUST                    The system shall
                                                  construct model context
                                                  from retrieved evidence
                                                  and a controlled
                                                  instruction template.

  FR-065                  MUST                    The system shall
                                                  instruct the LLM to
                                                  answer from supplied
                                                  evidence and to state
                                                  when evidence is
                                                  insufficient.

  FR-066                  MUST                    Answers shall include
                                                  citations to supporting
                                                  documents and page or
                                                  section references
                                                  where available.

  FR-067                  MUST                    Each citation shall
                                                  resolve to a document
                                                  and source location
                                                  that the requesting
                                                  user is authorized to
                                                  access.

  FR-068                  MUST                    The system shall not
                                                  fabricate document
                                                  names, page numbers,
                                                  quotations, or
                                                  citations.

  FR-069                  MUST                    The system shall handle
                                                  questions with no
                                                  relevant evidence
                                                  without presenting a
                                                  guessed answer as fact.

  FR-070                  MUST                    The system shall
                                                  distinguish
                                                  AI-generated responses
                                                  from original source
                                                  content.

  FR-071                  SHOULD                  The system should
                                                  support follow-up
                                                  questions using
                                                  relevant conversation
                                                  context while
                                                  rechecking
                                                  authorization for every
                                                  retrieval.

  FR-072                  SHOULD                  The system should allow
                                                  users to provide
                                                  feedback on answer
                                                  usefulness or
                                                  correctness.
  -----------------------------------------------------------------------

### 3.9 Conversation history

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  FR-073                  MUST                    The system shall create
                                                  and store a
                                                  conversation for an
                                                  authenticated user.

  FR-074                  MUST                    The system shall store
                                                  user questions and
                                                  assistant responses
                                                  associated with the
                                                  conversation.

  FR-075                  MUST                    Users shall only view
                                                  conversations they are
                                                  authorized to access.

  FR-076                  MUST                    Conversation history
                                                  shall not bypass
                                                  current document
                                                  permissions.

  FR-077                  SHOULD                  Users should be able to
                                                  rename and delete their
                                                  conversations.

  FR-078                  SHOULD                  The system should
                                                  retain references to
                                                  the documents and
                                                  chunks used to generate
                                                  each answer.
  -----------------------------------------------------------------------

### 3.10 Evaluation and administration

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  FR-079                  MUST                    The system shall
                                                  support a versioned
                                                  evaluation dataset
                                                  containing questions,
                                                  expected answers, and
                                                  relevant source
                                                  documents or passages.

  FR-080                  MUST                    The system shall
                                                  execute evaluation
                                                  questions against a
                                                  selected retrieval and
                                                  generation
                                                  configuration.

  FR-081                  MUST                    The system shall
                                                  calculate retrieval
                                                  metrics including
                                                  precision and recall at
                                                  configured cutoffs.

  FR-082                  MUST                    The system shall record
                                                  answer correctness and
                                                  faithfulness evaluation
                                                  results using
                                                  documented methods.

  FR-083                  MUST                    The system shall record
                                                  query latency and token
                                                  or resource usage where
                                                  available.

  FR-084                  MUST                    The system shall
                                                  estimate cost per
                                                  query, including
                                                  zero-cost local
                                                  inference where
                                                  applicable, and clearly
                                                  state the estimation
                                                  method.

  FR-085                  MUST                    The system shall
                                                  compare at least two
                                                  embedding models or two
                                                  chunking strategies
                                                  using the same
                                                  evaluation questions
                                                  and corpus.

  FR-086                  MUST                    The system shall retain
                                                  evaluation run
                                                  configuration, model
                                                  versions, dataset
                                                  version, and results.

  FR-087                  SHOULD                  Administrators should
                                                  be able to view
                                                  evaluation results in a
                                                  dashboard.

  FR-088                  SHOULD                  Administrators should
                                                  be able to export
                                                  evaluation results as
                                                  CSV or JSON.

  FR-089                  SHOULD                  The system should show
                                                  document-processing
                                                  counts and failure
                                                  rates.

  FR-090                  SHOULD                  The system should show
                                                  usage, latency, and
                                                  model resource metrics.
  -----------------------------------------------------------------------

**FR-091 (MUST):** The evaluation dashboard shall offer a Platform Super Admin-only RAG playground with a question field and ten copyable prompts from the synthetic evaluation dataset. Each request shall return every authorized chunk in the bounded retrieval result, in rank order, with its rank, source position and text. The playground shall show the grounded model-backed answer and citations, or the insufficient-evidence response. It shall use the synthetic corpus exclusively and enforce restricted-source permissions.

The playground shall use `gemini-3.5-flash-lite` for generation with `GEMINI_API_KEY` configured only on the backend. The UI shall identify the provider and explain that the submitted question and authorized synthetic excerpts are sent to Google. If the key is missing or Gemini is unavailable, the playground shall return a clear error. Organization question answering, conversations, and benchmark comparisons shall continue to use local Ollama.

## 4. Non-Functional Requirements

### 4.1 Security and privacy

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  NFR-SEC-001             MUST                    Passwords shall be
                                                  stored using a modern,
                                                  appropriately
                                                  configured
                                                  password-hashing
                                                  algorithm; plaintext
                                                  passwords shall never
                                                  be stored.

  NFR-SEC-002             MUST                    Authentication and
                                                  authorization shall be
                                                  enforced by the
                                                  backend.

  NFR-SEC-003             MUST                    All organization-owned
                                                  records shall be scoped
                                                  by organization ID.

  NFR-SEC-004             MUST                    Every document
                                                  retrieval path,
                                                  including search, chat,
                                                  citation, download, and
                                                  metadata access, shall
                                                  enforce authorization.

  NFR-SEC-005             MUST                    The system shall
                                                  validate and restrict
                                                  uploaded file types and
                                                  sizes.

  NFR-SEC-006             MUST                    The system shall
                                                  protect against path
                                                  traversal, unsafe file
                                                  names, and arbitrary
                                                  file execution.

  NFR-SEC-007             MUST                    Secrets and credentials
                                                  shall be provided
                                                  through environment
                                                  configuration or a
                                                  secrets mechanism, not
                                                  committed to source
                                                  control.

  NFR-SEC-008             MUST                    Logs shall avoid
                                                  recording passwords,
                                                  access tokens, and
                                                  unnecessary sensitive
                                                  document content.

  NFR-SEC-009             MUST                    The system shall treat
                                                  uploaded content and
                                                  retrieved passages as
                                                  untrusted data,
                                                  including possible
                                                  prompt-injection
                                                  instructions.

  NFR-SEC-010             MUST                    The system shall
                                                  prevent retrieved
                                                  content from changing
                                                  authorization rules or
                                                  system-level
                                                  instructions.

  NFR-SEC-011             MUST                    The system shall
                                                  validate that citations
                                                  belong to the
                                                  authorized retrieval
                                                  result set.

  NFR-SEC-012             SHOULD                  Data in transit should
                                                  use TLS in any network
                                                  deployment.

  NFR-SEC-013             SHOULD                  Stored files and
                                                  database backups should
                                                  be encrypted when
                                                  supported by the
                                                  deployment environment.

  NFR-SEC-014             SHOULD                  The system should
                                                  maintain an audit trail
                                                  for sensitive
                                                  administrative and
                                                  access-control changes.

  NFR-SEC-015             MUST                    The system shall define
                                                  and document
                                                  data-retention and
                                                  deletion behavior for
                                                  originals, extracted
                                                  text, chunks,
                                                  embeddings, and
                                                  conversation data.
  -----------------------------------------------------------------------

### 4.2 Performance

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  NFR-PER-001             MUST                    Under the documented
                                                  local benchmark
                                                  environment and normal
                                                  test load, keyword and
                                                  hybrid search should
                                                  return results within 3
                                                  seconds at the 95th
                                                  percentile, excluding
                                                  model generation.

  NFR-PER-002             MUST                    The system shall return
                                                  an upload
                                                  acknowledgement without
                                                  waiting for full
                                                  document processing.

  NFR-PER-003             MUST                    Document processing
                                                  shall not block
                                                  unrelated user-facing
                                                  API requests.

  NFR-PER-004             MUST                    The system shall record
                                                  end-to-end question
                                                  latency and, where
                                                  possible, retrieval,
                                                  reranking, and
                                                  generation timings
                                                  separately.

  NFR-PER-005             SHOULD                  The system should
                                                  support configurable
                                                  limits for retrieved
                                                  chunks and model
                                                  context size.

  NFR-PER-006             MUST                    Performance results
                                                  shall state hardware,
                                                  dataset size, model,
                                                  quantization,
                                                  concurrency, and test
                                                  method.
  -----------------------------------------------------------------------

### 4.3 Reliability and availability

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  NFR-REL-001             MUST                    A temporary failure in
                                                  an embedding or LLM
                                                  service shall not
                                                  corrupt the original
                                                  uploaded document.

  NFR-REL-002             MUST                    Failed background jobs
                                                  shall be visible and
                                                  recoverable.

  NFR-REL-003             MUST                    Processing retries
                                                  shall not create
                                                  duplicate active chunks
                                                  or embeddings.

  NFR-REL-004             MUST                    The system shall handle
                                                  unavailable model
                                                  services with a
                                                  controlled error or
                                                  retry response.

  NFR-REL-005             MUST                    Database transactions
                                                  shall protect
                                                  operations that update
                                                  related
                                                  document-processing
                                                  records.

  NFR-REL-006             SHOULD                  The deployment should
                                                  include a documented
                                                  database backup and
                                                  restore procedure.

  NFR-REL-007             SHOULD                  Health-check endpoints
                                                  should expose
                                                  application and
                                                  dependency readiness
                                                  without revealing
                                                  secrets.
  -----------------------------------------------------------------------

### 4.4 Scalability

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  NFR-SCL-001             MUST                    The application shall
                                                  separate
                                                  document-processing
                                                  work from interactive
                                                  API requests.

  NFR-SCL-002             MUST                    Workers shall be
                                                  capable of running as
                                                  separate processes from
                                                  the API.

  NFR-SCL-003             MUST                    Database queries shall
                                                  use appropriate indexes
                                                  for organization,
                                                  document, and retrieval
                                                  filters.

  NFR-SCL-004             MUST                    The architecture shall
                                                  allow worker
                                                  concurrency to be
                                                  increased independently
                                                  of API instances.

  NFR-SCL-005             SHOULD                  Storage shall be
                                                  abstracted so local
                                                  filesystem storage can
                                                  later be replaced with
                                                  S3-compatible object
                                                  storage.

  NFR-SCL-006             SHOULD                  Model inference shall
                                                  be accessed through an
                                                  interface that permits
                                                  changing the local
                                                  model or inference
                                                  server.
  -----------------------------------------------------------------------

### 4.5 Maintainability and testability

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  NFR-MNT-001             MUST                    The backend shall be
                                                  organized into clear
                                                  modules with defined
                                                  responsibilities.

  NFR-MNT-002             MUST                    Business logic shall
                                                  not be tightly coupled
                                                  to a specific LLM or
                                                  embedding provider.

  NFR-MNT-003             MUST                    Configuration shall be
                                                  externalized from
                                                  source code.

  NFR-MNT-004             MUST                    Public APIs and
                                                  important architecture
                                                  decisions shall be
                                                  documented.

  NFR-MNT-005             MUST                    Core business logic
                                                  shall have automated
                                                  unit tests.

  NFR-MNT-006             MUST                    Database,
                                                  authorization,
                                                  processing, and
                                                  retrieval flows shall
                                                  have integration tests.

  NFR-MNT-007             MUST                    The system shall
                                                  provide a repeatable
                                                  local environment using
                                                  Docker Compose or
                                                  documented equivalent
                                                  instructions.

  NFR-MNT-008             SHOULD                  Code quality checks,
                                                  formatting, linting,
                                                  and type checking
                                                  should run in
                                                  continuous integration.
  -----------------------------------------------------------------------

### 4.6 Observability

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  NFR-OBS-001             MUST                    The system shall
                                                  produce structured
                                                  application logs.

  NFR-OBS-002             MUST                    Each request and
                                                  background job shall
                                                  have a correlation
                                                  identifier.

  NFR-OBS-003             MUST                    Errors shall include
                                                  enough diagnostic
                                                  context for
                                                  troubleshooting without
                                                  exposing secrets or
                                                  sensitive content.

  NFR-OBS-004             MUST                    The system shall record
                                                  document-processing
                                                  duration and outcome.

  NFR-OBS-005             MUST                    The system shall record
                                                  retrieval and
                                                  generation latency.

  NFR-OBS-006             SHOULD                  The system should
                                                  expose metrics for
                                                  request volume, error
                                                  rate, queue depth, and
                                                  worker failures.

  NFR-OBS-007             SHOULD                  Distributed tracing
                                                  should be added if the
                                                  architecture grows to
                                                  multiple services.
  -----------------------------------------------------------------------

### 4.7 Portability and licensing

  -----------------------------------------------------------------------
  ID                      Priority                Requirement
  ----------------------- ----------------------- -----------------------
  NFR-PORT-001            MUST                    The application shall
                                                  be runnable locally
                                                  without a paid
                                                  third-party API.

  NFR-PORT-002            MUST                    Dependencies and model
                                                  versions shall be
                                                  documented and pinned
                                                  where practical.

  NFR-PORT-003            MUST                    The project shall
                                                  record relevant
                                                  software and model
                                                  licenses and usage
                                                  restrictions.

  NFR-PORT-004            MUST                    The application shall
                                                  provide reproducible
                                                  setup and deployment
                                                  instructions.

  NFR-PORT-005            SHOULD                  The application should
                                                  be deployable to a
                                                  Linux server without
                                                  changing core business
                                                  logic.
  -----------------------------------------------------------------------

## 5. Use Cases

### UC-001: Authenticate user

**Primary actor:** Employee, Organization Admin, or Platform Super
Admin\
**Preconditions:** User account exists and is active.

**Main flow:** 1. User opens the application. 2. User submits
credentials. 3. Backend validates credentials. 4. Backend creates an
authenticated session or issues tokens. 5. User is directed to the
appropriate workspace.

**Alternative flows:** - Invalid credentials: show a generic
authentication failure. - Inactive account: deny access and show an
appropriate message. - Authentication service unavailable: fail safely
without granting access.

**Postconditions:** User has an authenticated identity and organization
context.

### UC-002: Upload a document

**Primary actor:** Employee or Organization Admin\
**Preconditions:** User is authenticated and has upload permission.

**Main flow:** 1. User selects a PDF or DOCX file. 2. User supplies
optional metadata and access settings. 3. Backend validates the file and
authorization. 4. Original file is stored. 5. Document metadata and
initial status are saved. 6. A processing job is queued. 7. The
application returns the document ID and processing status.

**Alternative flows:** - Unsupported or malformed file: reject upload
with a clear reason. - File exceeds configured limit: reject upload. -
Storage unavailable: return an error and avoid creating a misleading
successful state. - Duplicate file detected: apply the configured
duplicate policy.

**Postconditions:** A document record exists and is queued for
processing, or the upload has failed cleanly.

### UC-003: Process a document

**Primary actor:** Background worker\
**Preconditions:** A valid document-processing job exists.

**Main flow:** 1. Worker claims the job. 2. Worker retrieves the
original file. 3. Worker extracts text or runs OCR where needed. 4.
Worker records page and section provenance. 5. Worker cleans and
normalizes extracted text. 6. Worker splits text into chunks. 7. Worker
generates embeddings. 8. Worker stores chunks, vectors, and model
metadata. 9. Worker marks the document as indexed.

**Alternative flows:** - Extraction fails: record failure and retry if
eligible. - OCR is required but unavailable: mark the document as failed
with a useful reason. - Embedding service fails: retry without losing
the original. - Job is delivered more than once: idempotency prevents
duplicate active derived data.

**Postconditions:** The document is searchable, or its failure is
visible and recoverable.

### UC-004: Search documents

**Primary actor:** Employee\
**Preconditions:** User is authenticated and has access to at least one
document.

**Main flow:** 1. User enters a keyword or natural-language query. 2.
Backend validates the query and user context. 3. Backend identifies the
user's authorized document set. 4. Keyword and vector searches run
within the permitted scope. 5. Results are combined and optionally
reranked. 6. The application displays relevant passages, document names,
and available page references.

**Alternative flows:** - No results: display a no-results message and
allow query refinement. - Search dependency unavailable: show a
controlled error. - User has no document access: return no accessible
results without revealing restricted document existence.

**Postconditions:** User receives only authorized search results.

### UC-005: Ask a question

**Primary actor:** Employee\
**Preconditions:** User is authenticated and can access relevant
documents.

**Main flow:** 1. User submits a question, optionally within an existing
conversation. 2. Backend validates the request and loads authorized
conversation context. 3. Retrieval searches only documents the user can
access. 4. Retrieved passages are reranked and selected. 5. Backend
constructs a bounded prompt containing the question and evidence. 6. LLM
generates an answer or indicates insufficient evidence. 7. Backend
validates citation references against the retrieved evidence and
authorization context. 8. Question, answer, and evidence references are
stored. 9. Application displays the answer and citations.

**Alternative flows:** - No relevant evidence: explain that the
available documents do not provide enough information. - LLM
unavailable: return a controlled failure and preserve the user's
question where appropriate. - Citation validation fails: do not display
invalid citations; record the issue. - User's permission changes during
the conversation: recheck access before returning source content.

**Postconditions:** The user receives a grounded answer with verifiable
citations, or a safe insufficient-evidence response.

### UC-006: Manage document permissions

**Primary actor:** Organization Admin\
**Preconditions:** Admin is authenticated and belongs to the
organization owning the document.

**Main flow:** 1. Admin selects a document or document group. 2. Admin
views current access settings. 3. Admin grants or revokes user/group
access. 4. Backend validates the admin's authority. 5. Backend saves the
change and records an audit event. 6. Subsequent document access
requests enforce the updated policy.

**Alternative flows:** - Admin attempts to change another organization's
permissions: deny the request. - Invalid user or group: reject the
change.

**Postconditions:** Access policy is updated and enforced by all
relevant application paths.

### UC-007: Review processing failures

**Primary actor:** Organization Admin\
**Preconditions:** Admin is authenticated and has document-management
permission.

**Main flow:** 1. Admin opens the processing-status view. 2. System
lists documents and their current processing states. 3. Admin filters
failed documents. 4. Admin reviews a safe error summary. 5. Admin
requests a retry. 6. System queues a new eligible processing attempt.

**Postconditions:** The retry is recorded and the document status is
updated.

### UC-008: Run an AI evaluation

**Primary actor:** Platform Admin or authorized evaluator\
**Preconditions:** Evaluation dataset and test configuration exist.

**Main flow:** 1. Evaluator selects a dataset version. 2. Evaluator
selects embedding, chunking, retrieval, reranking, and generation
configuration. 3. Evaluation runner executes the questions. 4. System
records retrieved source IDs, expected sources, answers, timings, and
resource usage. 5. System calculates configured retrieval and
answer-quality metrics. 6. Evaluator compares runs using the same
dataset and methodology.

**Alternative flows:** - Missing expected source labels: exclude
affected cases or mark them invalid. - Model unavailable: record an
incomplete run rather than silently dropping cases. - Evaluation
configuration changes: create a new run with a distinct configuration
record.

**Postconditions:** A reproducible evaluation run and report exist.

## 6. Acceptance Criteria

Acceptance criteria define observable evidence that a requirement is
satisfied. They should be automated where practical and manually
reviewed where human judgment is required.

### 6.1 Authentication and authorization

  -----------------------------------------------------------------------
  ID                      Acceptance criterion    Verification
  ----------------------- ----------------------- -----------------------
  AC-001                  Valid active users can  API integration test
                          authenticate.           

  AC-002                  Invalid credentials do  API integration test
                          not create an           
                          authenticated session.  

  AC-003                  An Employee cannot      Role authorization test
                          access admin-only       
                          endpoints.              

  AC-004                  A user from             Cross-tenant security
                          Organization A cannot   test
                          retrieve Organization   
                          B's document by         
                          changing an ID.         

  AC-005                  Unauthorized documents  Retrieval authorization
                          do not appear in        tests
                          keyword search, vector  
                          search, hybrid search,  
                          or chat context.        

  AC-006                  Revoking document       Permission-change
                          access prevents         integration test
                          subsequent retrieval    
                          and citation access.    
  -----------------------------------------------------------------------

**AC-003a (FR-005):** In a local SMTP inbox, follow each invitation link
through the frontend. A link visit alone must leave the invitation pending.
Acceptance requires terms agreement and valid credentials. Confirmed rejection
must grant no access. Closed tokens and cross-organization use must fail.

### 6.2 Upload and processing

  -----------------------------------------------------------------------
  ID                      Acceptance criterion    Verification
  ----------------------- ----------------------- -----------------------
  AC-007                  A valid PDF can be      API integration test
                          uploaded and receives a 
                          document ID.            

  AC-008                  A valid DOCX can be     API integration test
                          uploaded and receives a 
                          document ID.            

  AC-009                  Unsupported file types  Negative tests
                          and malformed files are 
                          rejected.               

  AC-010                  Upload acknowledgement  Timing / asynchronous
                          does not wait for full  workflow test
                          extraction and          
                          embedding.              

  AC-011                  A digital PDF produces  Extraction fixture test
                          extracted text          
                          associated with its     
                          source page where       
                          supported.              

  AC-012                  A scanned PDF is routed OCR integration test
                          through OCR when it has 
                          insufficient            
                          extractable text.       

  AC-013                  A processing failure is Worker integration test
                          visible and can be      
                          retried.                

  AC-014                  Replaying the same      Idempotency test
                          processing job does not 
                          create duplicate active 
                          chunks.                 
  -----------------------------------------------------------------------

### 6.3 Chunking and retrieval

  -----------------------------------------------------------------------
  ID                      Acceptance criterion    Verification
  ----------------------- ----------------------- -----------------------
  AC-015                  Every indexed chunk has Database integrity test
                          a document ID and       
                          organization ID.        

  AC-016                  Chunks preserve page or Chunk provenance test
                          section references when 
                          available.              

  AC-017                  Embeddings are stored   Database integration
                          with model and          test
                          dimension metadata.     

  AC-018                  Keyword search returns  Search integration test
                          matching content from   
                          authorized documents.   

  AC-019                  Semantic search         Retrieval benchmark
                          retrieves relevant      
                          passages for            
                          paraphrased queries.    

  AC-020                  Hybrid retrieval        Retrieval integration
                          combines lexical and    test
                          semantic candidate      
                          results.                

  AC-021                  Reranking, when         Retrieval
                          enabled, returns a      integration/security
                          ranked list and does    test
                          not remove              
                          authorization filters.  
  -----------------------------------------------------------------------

### 6.4 Question answering and citations

  -----------------------------------------------------------------------
  ID                      Acceptance criterion    Verification
  ----------------------- ----------------------- -----------------------
  AC-022                  A question about a      Golden-question test
                          known fact returns an   
                          answer supported by the 
                          test corpus.            

  AC-023                  A question with no      Abstention test
                          supporting evidence     
                          receives an             
                          insufficient-evidence   
                          response.               

  AC-024                  Every displayed         Citation integration
                          citation resolves to a  test
                          source document the     
                          user can access.        

  AC-025                  A citation includes a   Citation fixture test
                          page or section         
                          reference when that     
                          provenance exists.      

  AC-026                  The system does not     Adversarial test
                          invent a page number or 
                          document citation when  
                          none exists.            

  AC-027                  Retrieved document text Prompt-injection test
                          cannot override system  
                          security instructions.  

  AC-028                  Conversation follow-ups Conversation
                          recheck current         authorization test
                          permissions before      
                          retrieving evidence.    
  -----------------------------------------------------------------------

### 6.5 Conversation and administration

  -----------------------------------------------------------------------
  ID                      Acceptance criterion    Verification
  ----------------------- ----------------------- -----------------------
  AC-029                  A user's conversation   API integration test
                          history can be          
                          retrieved by that user. 

  AC-030                  Another user cannot     Authorization test
                          retrieve a private      
                          conversation without    
                          explicit permission.    

  AC-031                  Conversation records    Database integration
                          preserve references to  test
                          evidence used for       
                          answers.                

  AC-032                  An Organization Admin   Role and tenant
                          can view processing     integration test
                          states for their        
                          organization.           

  AC-033                  An authorized admin can Worker integration test
                          retry an eligible       
                          failed job.             
  -----------------------------------------------------------------------

### 6.6 Evaluation

  -----------------------------------------------------------------------
  ID                      Acceptance criterion    Verification
  ----------------------- ----------------------- -----------------------
  AC-034                  The evaluation dataset  Dataset validation
                          contains at least 100   
                          questions with expected 
                          answers and supporting  
                          source labels.          

  AC-035                  The evaluation runner   Evaluation integration
                          records the dataset and test
                          configuration version   
                          for each run.           

  AC-036                  Retrieval precision and Metric unit tests
                          recall are calculated   
                          at documented cutoffs.  

  AC-037                  Answer correctness and  Evaluation review
                          faithfulness are        
                          measured using          
                          documented human or     
                          model-assisted methods. 

  AC-038                  Latency is recorded per Benchmark test
                          question and summarized 
                          for each run.           

  AC-039                  Cost or resource usage  Evaluation report
                          per query is reported   review
                          with its calculation    
                          method.                 

  AC-040                  At least two embedding  Reproducible benchmark
                          models or chunking      
                          strategies are compared 
                          on the same dataset and 
                          corpus.                 

  AC-041                  Failed or incomplete    Evaluation failure test
                          evaluation cases remain 
                          visible in the report.  
  -----------------------------------------------------------------------

**AC-049 (FR-091):** In the actual frontend, a Platform Super Admin can copy one of ten prompts, submit a question, inspect all returned chunks in retriever order, and see the grounded answer or abstention. Backend tests verify role enforcement, exclusion of restricted synthetic and ordinary tenant documents, and cleanup of temporary records.

Verification also covers Gemini generation on the configured backend, a clear error without a key, and Ollama routing for existing generation paths.

For the synthetic Northflank portfolio deployment, use Gemini for question answering, conversations, the playground and benchmark generation. Use synthetic or public, non-sensitive content only. Store originals in a private Supabase Storage bucket shared by the API and Celery worker. Verify an upload reaches `indexed` and can be searched and answered through the deployed API. These choices apply to the portfolio deployment. Local development can use filesystem storage and local generation.

### 6.7 Operational and documentation readiness

  -----------------------------------------------------------------------
  ID                      Acceptance criterion    Verification
  ----------------------- ----------------------- -----------------------
  AC-042                  A new developer can     Clean-environment setup
                          start the application   test
                          by following the        
                          README.                 

  AC-043                  The application can run Offline/local
                          without a paid API key. configuration test

  AC-044                  Automated unit and      CI or local test run
                          integration tests can   
                          be executed using       
                          documented commands.    

  AC-045                  Architecture diagrams   Documentation review
                          and key architecture    
                          decisions are included. 

  AC-046                  API documentation is    OpenAPI review
                          available for           
                          implemented endpoints.  

  AC-047                  Security, failure       Documentation review
                          handling, backup, and   
                          deployment limitations  
                          are documented.         

  AC-048                  A live demonstration or Demo review
                          recorded walkthrough    
                          shows the main user     
                          journeys.               
  -----------------------------------------------------------------------

## 7. AI Evaluation Methodology

### 7.1 Evaluation dataset

The initial benchmark shall contain at least 100 questions. The
recommended target is 150 questions, with coverage across:

-   Direct fact lookup.
-   Questions requiring multiple passages.
-   Questions requiring information from more than one document.
-   Questions involving exclusions, exceptions, dates, and numerical
    limits.
-   Paraphrased questions.
-   Ambiguous questions.
-   Questions with no answer in the corpus.
-   Questions that attempt to elicit information from unauthorized
    documents.
-   Questions containing misleading assumptions.

Each record should include:

-   Unique question ID.
-   Question text.
-   Expected answer or answer points.
-   Relevant document IDs.
-   Relevant chunk or page labels where possible.
-   Question category and difficulty.
-   Whether the expected behavior is answer or abstain.

The dataset should be versioned. Evaluation documents must be synthetic,
public-domain, or appropriately licensed for portfolio use.

### 7.2 Retrieval metrics

For a query, let the expected relevant passages be the ground-truth set
and the retrieved passages be the system result.

-   **Precision@K:** Relevant retrieved passages divided by all
    retrieved passages in the top K.
-   **Recall@K:** Relevant retrieved passages in the top K divided by
    all known relevant passages.
-   **MRR:** Measures how early the first relevant result appears.
-   **nDCG@K:** Measures ranking quality when relevance has multiple
    grades.

The benchmark must state how relevance labels are defined and how
multiple valid supporting passages are handled.

### 7.3 Answer metrics

-   **Correctness:** Does the answer correctly address the expected
    answer points?
-   **Faithfulness:** Are the answer's claims supported by the retrieved
    evidence?
-   **Citation validity:** Do cited documents and locations exist and
    support the associated claims?
-   **Abstention quality:** Does the system avoid guessing when evidence
    is absent?
-   **Completeness:** Does the answer include the important expected
    information without unnecessary unsupported claims?

Use human review for a representative sample. If an LLM judge is used,
document its model, prompt, limitations, and agreement with human
judgments.

### 7.4 Performance and resource metrics

Record:

-   End-to-end latency.
-   Retrieval latency.
-   Reranking latency.
-   Generation latency.
-   Time to first token where available.
-   Input and output tokens where available.
-   CPU and memory use for local models.
-   Model and quantization details.
-   Estimated cost per query.

For local inference, report actual infrastructure/resource usage rather
than claiming that inference has no cost. A zero API bill does not mean
compute is free.

### 7.5 Comparison rules

When comparing embedding models or chunking strategies:

1.  Use the same documents and evaluation questions.
2.  Keep other variables constant where possible.
3.  Record all model and configuration versions.
4.  Compare retrieval metrics and downstream answer metrics.
5.  Include latency and memory/resource use.
6.  Report limitations and failures.
7.  Do not claim one approach is better based on a few selected
    examples.

## 8. Data Requirements and Conceptual Entities

The implementation is expected to include at least the following
conceptual entities:

  -----------------------------------------------------------------------
  Entity                              Purpose
  ----------------------------------- -----------------------------------
  Organization                        Tenant/customer boundary

  User                                Authenticated person

  OrganizationMembership              User's role and membership in an
                                      organization

  Document                            Original file metadata and
                                      processing state

  DocumentPermission                  User/group access rules for a
                                      document

  DocumentVersion                     Optional document revision history

  ProcessingJob                       Background processing state and
                                      attempts

  ExtractedPage                       Extracted text and page provenance

  DocumentChunk                       Chunk text, order, and source
                                      references

  Embedding                           Vector and model metadata
                                      associated with a chunk

  Conversation                        User conversation container

  Message                             User question or assistant response

  MessageEvidence                     Links an answer to retrieved chunks
                                      and documents

  EvaluationDataset                   Versioned test dataset

  EvaluationQuestion                  Question, expected answer, and
                                      relevance labels

  EvaluationRun                       Configuration and execution
                                      metadata

  EvaluationResult                    Per-question metrics, answer,
                                      latency, and outcome

  AuditEvent                          Security-relevant or administrative
                                      activity
  -----------------------------------------------------------------------

The final relational model and constraints will be defined during
database design.

## 9. External Interfaces

### 9.1 User interface

The React and TypeScript application built with Vite and shadcn/ui shall provide the following:

-   A public EDI landing page at / that introduces document ingestion, search, cited answers, and access controls. Its Sign in action opens the existing authentication flow. Light and dark modes share the application theme preference and apply to all page content and controls.
-   Authentication screens.
-   Organization and user administration.
-   Document upload and document library.
-   Processing status and failure details.
-   Search interface.
-   Question-and-answer interface with citations.
-   Conversation history.
-   Evaluation dashboard for authorized users.
-   Synthetic RAG playground for Platform Super Admins.

### 9.2 API interface

The FastAPI application shall expose versioned REST endpoints for
authentication, organizations, users, documents, search, conversations,
and evaluations.

Exact endpoint paths, payload schemas, pagination, error formats, and
authentication mechanics will be defined in the API specification.

### 9.3 Model interfaces

Embedding and generation capabilities shall be accessed through internal
interfaces so that the application can switch between locally hosted
models without rewriting business logic.

### 9.4 Storage interfaces

Original document storage shall be accessed through an abstraction.
Local filesystem storage is acceptable for development; an S3-compatible
object store may be introduced later.

## 10. Error Handling Requirements

The application shall:

-   Return consistent, documented API error structures.
-   Distinguish validation, authorization, not-found, dependency, and
    internal errors.
-   Avoid exposing stack traces, credentials, or sensitive content to
    users.
-   Record diagnostic details in protected logs.
-   Use retry policies only for failures likely to be transient.
-   Avoid retrying permanent validation or authorization failures.
-   Preserve the original file if downstream AI processing fails.
-   Show users whether a document is queued, processing, indexed, or
    failed.

## 11. Testing Strategy

  -----------------------------------------------------------------------
  Test level                          Focus
  ----------------------------------- -----------------------------------
  Unit tests                          Chunking, metadata validation,
                                      ranking utilities, metric
                                      calculations, business rules

  Integration tests                   Database, storage, job queue,
                                      extraction, embeddings, retrieval

  API tests                           Authentication, validation,
                                      authorization, response contracts

  Security tests                      Tenant isolation, IDOR, permission
                                      revocation, prompt injection,
                                      malicious files

  End-to-end tests                    Upload-to-index and
                                      question-to-citation journeys

  AI evaluations                      Retrieval, answer correctness,
                                      faithfulness, abstention, citation
                                      quality

  Performance tests                   Search latency, ingestion
                                      throughput, query latency, memory
                                      use
  -----------------------------------------------------------------------

Tests must use synthetic fixtures or appropriately licensed documents.
Unit tests should not require a live LLM. External or local model
integration tests may be separated from the default fast test suite.

## 12. Proposed Free and Open-Source Technology Baseline

This is a recommended baseline for the portfolio project, not a
requirement to use every tool regardless of fit.

  -----------------------------------------------------------------------
  Capability              Recommended choice      Reason / trade-off
  ----------------------- ----------------------- -----------------------
  Frontend                React + TypeScript +   Mature ecosystem and no
                          Vite + shadcn/ui       license fee

  Backend                 Python + FastAPI        Strong Python AI
                                                  ecosystem and automatic
                                                  OpenAPI documentation

  Database                PostgreSQL              Reliable relational
                                                  database

  Vector search           pgvector                Keeps vector data close
                                                  to relational metadata
                                                  and authorization
                                                  filters

  Keyword search          PostgreSQL full-text    Avoids a separate
                          search                  search service
                                                  initially

  Background jobs         Celery                  Mature Python task
                                                  queue

  Queue/cache             Valkey or               Open-source option;
                          Redis-compatible        verify the selected
                          service                 release's license and
                                                  compatibility

  PDF extraction          PyMuPDF                 Fast PDF text
                                                  extraction; review
                                                  licensing for intended
                                                  distribution

  DOCX extraction         python-docx             Established Python
                                                  library

  OCR                     Tesseract               Local OCR without
                                                  per-page API charges

  Embeddings              Sentence Transformers   Locally runnable
                                                  embedding models

  LLM inference           Ollama or llama.cpp     Local model serving;
                                                  benchmark resource use

  Reranking               Cross-encoder from      Local reranking;
                          Sentence Transformers   additional compute cost

  Testing                 Pytest, HTTPX,          Open-source test
                          Playwright              tooling

  Containers              Docker Compose          Repeatable local
                                                  environment; observe
                                                  Docker Desktop
                                                  licensing terms

  AI tracing / evaluation Self-hosted Langfuse or Avoids a mandatory
                          a lightweight custom    hosted subscription;
                          evaluation store        verify current
                                                  self-hosting
                                                  requirements and
                                                  license
  -----------------------------------------------------------------------

Model selection must consider quality, speed, memory, context length,
language support, and license. A model being downloadable for free does
not automatically mean every commercial use is permitted.

## 13. Traceability Matrix

This matrix links business goals to software requirements and acceptance
evidence.

  -----------------------------------------------------------------------
  Business goal           Related requirements    Acceptance evidence
  ----------------------- ----------------------- -----------------------
  Faster information      FR-052 to FR-061        AC-018 to AC-021 and
  discovery                                       benchmark latency

  Secure document access  FR-009 to FR-016;       AC-003 to AC-006
                          NFR-SEC-001 to          
                          NFR-SEC-015             

  Reliable document       FR-017 to FR-043        AC-007 to AC-014
  ingestion                                       

  Grounded AI answers     FR-062 to FR-072        AC-022 to AC-028

  Conversation continuity FR-073 to FR-078        AC-029 to AC-031

  Measurable AI quality   FR-079 to FR-090        AC-034 to AC-041

  Interactive RAG testing FR-091                 AC-049

  Maintainable deployment NFR-MNT and NFR-PORT    AC-042 to AC-048
  -----------------------------------------------------------------------

## 14. Open Decisions Requiring Confirmation

These decisions must be confirmed before the design is treated as final:

1.  **Deployment:** Local development first, free-tier cloud deployment,
    or self-hosted server?
2.  **Tenant model:** Shared multi-tenant platform or separate
    deployment per organization?
3.  **Document support:** Digital PDFs and DOCX only, mixed scanned
    documents, or advanced table/layout extraction?
4.  **Maximum upload size:** What file size should be accepted?
5.  **Document volume:** How many documents and pages should the initial
    benchmark contain?
6.  **User volume:** How many concurrent users should the performance
    test simulate?
7.  **Retention:** How long should originals, extracted content,
    conversations, and audit records be retained?
8.  **Permissions:** Are roles sufficient, or are department/group-level
    permissions required in the first release?
9.  **OCR languages:** English only initially, or additional languages?
10. **Evaluation review:** Who will label expected answers and judge
    answer correctness?

## 15. Definition of Done for the Initial Release

The initial release is considered complete when:

-   All MUST functional requirements have implementation evidence.
-   Critical tenant-isolation and document-permission tests pass.
-   PDF and DOCX ingestion works, with scanned-PDF OCR for the supported
    test cases.
-   Search and question answering work against the test corpus.
-   Answers provide valid source citations or abstain when evidence is
    insufficient.
-   At least 100 labeled evaluation questions are available.
-   Two embedding models or chunking strategies have been compared under
    a reproducible setup.
-   Retrieval, answer quality, latency, and resource/cost measurements
    are documented.
-   Automated unit, integration, and end-to-end tests are available.
-   Docker-based setup and deployment instructions work from a clean
    environment.
-   Architecture, API, security, failure-handling, and model-selection
    decisions are documented.
-   A demonstration shows the key user journeys.

------------------------------------------------------------------------

**End of document**
