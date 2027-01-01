# 01 --- Business Requirements Document (BRD)

**Project:** Enterprise Document Intelligence Platform\
**Document type:** Business Requirements Document\
**Version:** 1.0\
**Status:** Draft for stakeholder validation\
**Prepared for:** Fictional enterprise insurance client\
**Prepared by:** Solution Architecture / AI Engineering Team\
**Date:** 2 December 2026

------------------------------------------------------------------------

## 1. Executive Summary

The organization manages a growing collection of business documents,
including insurance policies, claims documents, underwriting materials,
procedures, and operational reports. Employees often need to search
across these documents to find specific clauses, conditions, exclusions,
dates, limits, or procedural instructions.

Today, this work can require manually opening files, searching
individual documents, and comparing information across multiple sources.
This consumes employee time and makes it harder to provide consistent,
traceable answers.

The proposed Enterprise Document Intelligence Platform will provide a
secure workspace where authorized employees can upload documents, search
their contents, and ask natural-language questions. The system will
retrieve relevant passages and use an AI language model to produce
answers grounded in those passages. Answers will include citations that
help users verify the information in the original documents.

The platform is intended to assist employees with document discovery and
information retrieval. It will not independently make insurance, legal,
medical, underwriting, or claims decisions.

This is a portfolio implementation based on a realistic enterprise
scenario. Business assumptions in this document must be validated before
treating the requirements as a real client's approved specification.

## 2. Business Background

The fictional client is an insurance organization with several
departments and a large document collection. Documents may be stored in
different folders or systems and may vary in format, quality, length,
and structure.

Typical users include claims officers, policy administrators,
underwriters, compliance staff, department managers, and platform
administrators.

The organization wants to make relevant information easier to find while
preserving confidentiality, access controls, and the ability to verify
answers against original source documents.

## 3. Business Problem

The current document retrieval process creates several business
challenges:

1.  **Time-consuming searches:** Employees may need to open multiple
    files and search manually.
2.  **Fragmented information:** Relevant information can be spread
    across many documents and departments.
3.  **Inconsistent interpretation:** Different employees may find or
    interpret different passages when answering similar questions.
4.  **Limited traceability:** An answer without a precise source
    reference is difficult to verify.
5.  **Access-control risk:** Documents may contain confidential
    information that should only be available to approved users.
6.  **Growing document volumes:** Manual processes become less efficient
    as the document collection grows.

## 4. Business Objectives

The platform should:

-   Reduce the time employees spend locating relevant information.
-   Make document contents searchable using both keywords and
    natural-language questions.
-   Provide answers grounded in retrieved source material.
-   Display citations that identify the source document and page or
    section where possible.
-   Protect confidential information through organization and
    document-level authorization.
-   Support a growing document collection without requiring a complete
    redesign.
-   Provide measurable evidence of retrieval and answer quality.
-   Give administrators visibility into document processing, errors,
    usage, latency, and evaluation results.

## 5. Expected Business Outcomes and Success Measures

The following are proposed targets for the portfolio project. They are
hypotheses to test, not guaranteed outcomes.

  ------------------------------------------------------------------------
  Business outcome      Proposed measure                    Initial target
  --------------------- --------------------- ----------------------------
  Faster information    Median time to find                  50% reduction
  discovery             an answer compared    
                        with a manual         
                        baseline              

  Relevant search       Recall@10 on a                       At least 0.85
  results               curated evaluation    
                        set                   

  Useful answers        Human-reviewed answer                At least 0.80
                        correctness on the    
                        evaluation set        

  Evidence-based        Faithfulness score on                At least 0.90
  answers               the evaluation set    

  Verifiable responses  Answers with valid                   At least 0.95
                        citations when        
                        supporting evidence   
                        exists                

  Secure access         Unauthorized                                     0
                        document-access tests 
                        that succeed          

  Processing visibility Documents with a                              100%
                        visible processing    
                        state                 

  Operational           Recoverable transient   Demonstrated through tests
  resilience            processing failures   
  ------------------------------------------------------------------------

Metrics must be calculated using a documented evaluation dataset and
methodology. The team must report failures and limitations rather than
presenting targets as achieved without evidence.

## 6. Stakeholders

  -----------------------------------------------------------------------
  Stakeholder                         Interest / responsibility
  ----------------------------------- -----------------------------------
  Executive sponsor                   Owns business objectives and
                                      approves project scope

  Business product owner              Prioritizes workflows and validates
                                      requirements

  Department managers                 Define document access and
                                      department workflows

  Employees / end users               Upload, search, and ask questions
                                      about authorized documents

  Organization administrator          Manages users, roles, document
                                      access, and organization settings

  Platform administrator              Manages platform-wide configuration
                                      and organizations

  IT / security team                  Reviews identity, data protection,
                                      security, and operational controls

  AI / engineering team               Designs, builds, evaluates,
                                      deploys, and maintains the platform
  -----------------------------------------------------------------------

## 7. Users and Business Roles

The initial product will support three platform roles:

-   **Platform Super Admin:** Manages organizations and platform-level
    configuration. This role is not intended for routine access to
    organization document content.
-   **Organization Admin:** Manages users, organization settings,
    document collections, and access permissions within their
    organization.
-   **Employee:** Uploads, searches, and asks questions about documents
    they are authorized to access.

Document access must be enforced by the backend. Hiding a document or
action in the user interface is not an access-control mechanism.

## 8. Proposed Business Capabilities

1.  Organization and user management.
2.  Authentication and role-based authorization.
3.  Document upload and storage.
4.  Document validation and processing.
5.  Text extraction and OCR for scanned PDFs.
6.  Document chunking and metadata management.
7.  Semantic and keyword search.
8.  Hybrid retrieval and reranking.
9.  Grounded question answering with source citations.
10. Conversation history.
11. Document-level access control.
12. Processing and operational monitoring.
13. AI evaluation and model/chunking comparisons.

## 9. Scope

### 9.1 In scope for the initial release

-   Multi-organization application model, subject to stakeholder
    confirmation.
-   PDF and DOCX upload.
-   Digital PDF and DOCX text extraction.
-   OCR for scanned PDFs.
-   Document metadata and processing status.
-   Configurable text chunking.
-   Embedding generation using locally runnable models.
-   PostgreSQL full-text search and pgvector similarity search.
-   Hybrid retrieval and reranking.
-   Question answering using a locally runnable LLM by default.
-   Source citations with document and page references where extraction
    permits.
-   User authentication and role-based access.
-   Email invitations with explicit acceptance of organization access terms
    or confirmed rejection.
-   Organization isolation and document-level permissions.
-   Conversation history.
-   Background processing and retry handling.
-   Evaluation dataset, benchmark runner, and evaluation dashboard.
-   Platform Super Admin playground for testing RAG against the synthetic evaluation corpus using Google Gemini when configured.
-   A Northflank Sandbox portfolio deployment using synthetic documents and prompts, Supabase PostgreSQL and private Storage, Aiven Valkey, and Gemini generation.
-   Automated tests, logging, deployment documentation, and a recorded
    demonstration.

### 9.2 Out of scope for the initial release

-   Automated approval or rejection of insurance claims.
-   Automated underwriting or premium calculations.
-   Legal, medical, or financial advice.
-   Training a foundation model from scratch.
-   Handwriting recognition.
-   Guaranteed extraction of every complex table, chart, stamp, or
    image.
-   Excel and PowerPoint ingestion.
-   Enterprise single sign-on (SAML/OIDC federation with a client's
    identity provider).
-   Deep integrations with policy administration, claims, or document
    management systems.
-   Complex document approval and e-signature workflows.
-   Production-grade multi-region disaster recovery.
-   A contractual service-level agreement.

These items may be considered in later releases after business
validation.

## 10. Key Business Rules

1.  Every document must belong to exactly one organization.
2.  A user may only access documents permitted by their organization
    membership and assigned permissions.
3.  A user must not discover another organization's document through
    search, chat, citations, metadata, or error messages.
4.  AI answers must be based on retrieved document evidence.
5.  The system must distinguish source-backed statements from
    information it cannot establish.
6.  The system must not invent citations, page numbers, clauses, or
    document contents.
7.  If evidence is insufficient, the system should say so rather than
    guess.
8.  Uploaded documents are untrusted input. Instructions contained in a
    document must not override system security rules or AI instructions.
9.  Original files must be preserved separately from extracted text and
    derived chunks.
10. Reprocessing a document must not create uncontrolled duplicate
    records or duplicate active chunks.
11. Deleting or revoking access to a document must also prevent access
    to its derived content through search and question answering.
12. AI-generated responses are decision-support information and require
    human judgment for consequential business decisions.

## 11. Assumptions

The following assumptions are used to create this portfolio
specification:

-   The initial client is represented by an insurance organization.
-   The platform will support multiple organizations in one application.
-   The first release will handle digital PDFs, scanned PDFs, and DOCX
    files.
-   The platform will be developed locally first and designed so it can
    later be deployed to a server.
-   The system will use open-source software and locally runnable AI
    models as its default operating mode.
-   The development environment has limited memory, so small and
    quantized models may be required.
-   The evaluation corpus will contain synthetic, public-domain, or
    appropriately licensed documents. Real confidential customer
    documents will not be used in the public portfolio.
-   Initial performance targets will be tested on a documented local
    hardware configuration.

These assumptions remain provisional until the project owner confirms
them.

## 12. Constraints

-   No mandatory paid APIs, subscriptions, or proprietary hosted
    services.
-   Prefer open-source components with permissive or otherwise suitable
    licenses.
-   The platform must be demonstrable on a developer workstation.
-   Model quality and speed may be constrained by available RAM, CPU,
    and optional GPU resources.
-   External hosting is optional and must not be required for the core
    demonstration.
-   The project must document model licenses, data sources, limitations,
    and resource requirements.

## 13. Risks and Mitigations

  -----------------------------------------------------------------------
  Risk                    Potential impact        Proposed mitigation
  ----------------------- ----------------------- -----------------------
  Poor source-document    Incorrect or incomplete OCR, extraction checks,
  quality                 extraction              warnings, and
                                                  representative test
                                                  files

  Weak retrieval          Relevant passages are   Hybrid retrieval,
                          missed                  reranking, and
                                                  retrieval benchmarks

  Hallucinated answers    Users may trust         Grounding instructions,
                          unsupported statements  citations, abstention,
                                                  and faithfulness
                                                  evaluation

  Cross-organization data Confidentiality breach  Tenant-scoped queries,
  leakage                                         authorization checks,
                                                  isolation tests, and
                                                  security review

  Prompt injection in     Document content        Treat extracted content
  files                   attempts to manipulate  as untrusted data;
                          the model               isolate instructions
                                                  and test attacks

  Local model is too slow Poor user experience    Benchmark smaller
                                                  quantized models and
                                                  allow model
                                                  configuration

  Processing failures     Documents remain        Background jobs,
                          unavailable             retries, idempotency,
                                                  and visible failure
                                                  states

  Cost or license changes Deployment becomes      Prefer local
                          difficult               open-source components
                                                  and record licenses and
                                                  versions

  Scope expansion         Delayed completion      Prioritized
                                                  requirements and
                                                  explicit change control
  -----------------------------------------------------------------------

## 14. Dependencies

-   A representative set of safe test documents.
-   A development machine capable of running the application and
    selected models.
-   Open-source libraries and model weights with compatible licenses.
-   Defined user roles and example document access policies.
-   A labeled evaluation dataset with expected answers and supporting
    sources.
-   Stakeholder review of the business rules and acceptance criteria.

## 15. Approval and Change Control

This BRD is a draft for the portfolio scenario. Before implementation,
the project owner should review:

-   Business objectives and success measures.
-   User roles and organization model.
-   Document formats and expected volumes.
-   Security and data-retention expectations.
-   Scope boundaries and exclusions.
-   Performance targets and available hardware.

Changes should be recorded with the reason, affected requirements, and
impact on architecture, schedule, testing, and cost.

## 16. Glossary

  -----------------------------------------------------------------------
  Term                                Meaning
  ----------------------------------- -----------------------------------
  RAG                                 Retrieval-Augmented Generation:
                                      retrieving relevant information
                                      before asking an LLM to generate an
                                      answer

  Embedding                           A numeric representation of text
                                      used to compare semantic similarity

  Chunk                               A smaller segment of a document
                                      used for indexing and retrieval

  Vector search                       Search based on similarity between
                                      embedding vectors

  Keyword search                      Search based on matching terms or
                                      text

  Hybrid search                       Combining keyword and vector search

  Reranking                           Reordering retrieved passages
                                      according to their relevance to a
                                      query

  Citation                            A reference to the source document
                                      and location supporting an answer

  OCR                                 Optical Character Recognition:
                                      extracting text from images or
                                      scanned pages

  Tenant                              An organization using the shared
                                      platform

  Faithfulness                        The extent to which an answer is
                                      supported by the supplied evidence

  Idempotency                         The property that repeating an
                                      operation does not create
                                      unintended duplicate effects
  -----------------------------------------------------------------------

------------------------------------------------------------------------

**End of document**
