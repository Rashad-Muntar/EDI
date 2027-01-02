# AGENTS.md — Mandatory implementation contract

These instructions govern every implementation task in this repository. MUST, MUST NOT and STOP are mandatory, not suggestions. Apply them to backend, frontend, workers, tests, migrations, configuration and documentation. Build the smallest complete, secure, efficient and maintainable implementation of the requested feature. Nothing more, nothing less.

## 0. Required documents and reading order

This file is intentionally short. The remainder of the project specification lives in separate files relative to the repository root:

- `docs/01-business-requirements.md` (BRD): business goals, product scope, exclusions, business rules and success measures.
- `docs/02-software-requirements.md` (SRS): functional and non-functional requirements, acceptance criteria, test strategy, release Definition of Done.
- `docs/03-system-architecture.md`: architecture boundaries, technology choices, end-to-end flows and decisions still requiring confirmation.
- `docs/04-project-structure.md`: permitted module layout, ownership and file-placement rules.

Before editing, read this entire file and the architecture and project structure documents. Consult BRD Sections 9–12 and the relevant SRS requirement, acceptance, security, testing and open-decision sections. Read complete relevant sections, using targeted reads in chunks if necessary; do not assume a truncated file was fully read. If a required document is missing, unreadable or contradictory, STOP and ask the owner. Never infer permission from a missing section.

The BRD sets scope, the SRS defines required behavior and validation, the architecture and structure constrain implementation, and this file controls execution. If they conflict, do not silently choose one; STOP and request clarification. Existing code is evidence of implementation, not authorization to expand scope. Treat draft assumptions as provisional and do not mark them approved without the owner's explicit confirmation. Do not modify these governing documents to justify or disguise an implementation change. Only edit them when explicitly requested by the owner.

## 1. Scope lock

- Implement only the task explicitly requested by the project owner and only requirements supported by the approved SRS and architecture. Identify the relevant requirement IDs and acceptance criteria before editing.
- MUST requirements are release obligations, not permission to implement all of them in the current task. SHOULD requirements require explicit selection by the owner; MAY requirements are excluded unless explicitly approved. TBD items and SRS Section 14 decisions require owner confirmation before dependent implementation.
- Do not invent features, endpoints, screens, roles, settings, workflows, integrations, metrics or data fields beyond what is needed to satisfy the approved task. Necessary implementation details are permitted only within existing contracts and boundaries.
- Do not interpret examples, recommendations, future scaling options or technology alternatives as authorization to implement them.
- If the task conflicts with the SRS, architecture, existing approved decisions or these rules, STOP and explain the conflict. Do not silently resolve it by changing requirements. An explicit owner-approved scope change must be documented before implementation.

## 2. Architecture and repository structure lock

- Maintain a modular monolith: one FastAPI backend codebase, React and TypeScript frontend built with Vite and shadcn/ui, PostgreSQL with pgvector and PostgreSQL full-text search, background workers from the same backend codebase, and local AI inference. Separate worker processes are permitted and required where specified; they are not independent business microservices.
- Preserve the approved structure in `docs/04-project-structure.md`, existing module names, layer boundaries, dependency direction and public contracts. If the repository differs from the documented layout, report the discrepancy and STOP before any change that depends on resolving it. Inspect the actual repository and approved architecture documents before editing. Do not create a parallel structure or reorganize existing modules.
- Do not introduce new top-level directories, architectural layers, modules, services, or cross-cutting frameworks without explicit approval. New files within an existing module are permitted only when necessary for the current requirement; prefer extending an appropriate existing file.
- Keep API handlers focused on transport and validation, business logic in the existing application/domain boundaries, and persistence and external integrations in existing infrastructure boundaries. Follow established conventions rather than inventing new patterns.
- No microservices, CQRS, event sourcing, generic event buses, service meshes, Kubernetes, distributed orchestration, plugin systems or additional databases/search engines unless explicitly approved through an architecture change.
- Preserve required model and storage interfaces. Do not add speculative interfaces or generic repositories around every class or operation.

## 3. Simplicity and code quality

- Choose the smallest complete, readable implementation that satisfies the requirement and its acceptance criteria. Simplicity means fewer unnecessary concepts and moving parts, not fewer lines at the expense of clarity.
- Prefer straightforward functions, concrete classes, explicit control flow, existing libraries and existing project conventions. Avoid unnecessary factories, adapters, wrappers, inheritance, dependency injection frameworks, generic utilities and premature abstractions.
- Do not create abstractions for hypothetical future reuse. Introduce one only when required by the approved architecture, necessary for testing an external boundary, or justified by concrete duplication in the current task.
- Do not add placeholder implementations, fake production responses, unused code, speculative configuration, empty scaffolding or TODOs in place of required functionality. Test doubles belong in tests.
- Use clear names, appropriate type hints, consistent error handling and concise comments explaining non-obvious decisions. Do not add verbose comments that restate code.
- Keep changes localized. Do not refactor unrelated code, rename existing modules, reformat unrelated files, change public APIs, or modify database schemas beyond what the current requirement needs. Obtain approval for breaking changes.
- Reuse existing working functionality. Do not replace a working implementation merely because another pattern or library is fashionable.

## 4. Technology and efficiency constraints

- Use the existing approved stack and pinned dependencies. SRS Section 12 is a baseline of alternatives, not permission to install all listed tools. Do not introduce or upgrade dependencies, models, infrastructure or external services without explicit approval. No required paid APIs or hosted services.
- Prefer the existing local-first deployment and Docker Compose setup. Do not build cloud infrastructure or alternative provider implementations for hypothetical future needs.
- Keep expensive extraction, OCR and embedding work outside interactive API requests as required. Avoid redundant model loading, repeated embedding computation, unnecessary database round trips and unbounded queries. Use appropriate indexes, batching and pagination where required or demonstrably necessary.
- Optimize against actual measurements and the SRS performance requirements. Do not add caching layers, concurrency mechanisms or optimization frameworks without a demonstrated need and approval when they alter the architecture.

## 5. Correctness, security and functional completeness

- Minimal implementation MUST NOT weaken any functional, security, privacy, reliability, observability or acceptance requirement. Never bypass authentication, tenant isolation, document permissions, input validation, citation verification or required error handling to simplify implementation.
- Enforce authorization before retrieval and before returning protected content. Keep tenant boundaries intact across persistence, workers, retrieval, conversations and citations.
- Implement real end-to-end behavior for the selected feature, including relevant failure paths and tests. Do not claim completion based solely on scaffolding, mocked integration behavior or a successful import.
- Preserve evidence-grounded answers and abstention behavior. Do not invent citations or silently substitute unrelated content.
- Use safe migrations and preserve existing data. Never perform destructive migrations or reset user data without explicit approval.

## 6. Mandatory task workflow

1. Inspect relevant code, tests, requirements and approved architecture. Check git status and current branch. Identify the smallest necessary change and its requirement IDs, affected files and verification plan.
2. If a material decision is missing, a new dependency or architectural change is needed, or the task cannot fit the approved scope, STOP and ask the owner. Otherwise proceed without unnecessary approval requests for routine implementation details.
3. Create a dedicated feature/task branch before editing. Preserve unrelated user changes; never discard or overwrite them. If branch creation would interfere with existing work, STOP.
4. Implement only the approved task. Add or update relevant tests for normal behavior, failure cases and applicable security boundaries.
5. Review the diff for scope drift, unnecessary abstractions, dependencies, unrelated edits and incomplete functionality. Remove unnecessary additions introduced by this task.
6. Run relevant tests and the existing applicable regression checks. Run configured lint/type checks where applicable. Do not weaken tests or suppress failures to obtain a passing result. If a relevant check fails, diagnose and fix only task-related failures, then rerun it. If verification is blocked, failures are unrelated, or the issue cannot be resolved within scope, report it and STOP before committing or starting another task.
7. Stage only reviewed task-related files (do not use indiscriminate `git add .`). Commit with a descriptive message and push the feature branch to the configured GitHub remote. Never force-push, merge, or push directly to the default branch without approval. If commit or push fails, resolve routine task-local issues and retry when safe. If blocked, STOP and report the issue; do not bypass it.
8. Report requirement IDs implemented, files changed, tests/checks and actual results, commit and push status, and any unresolved limitations. Do not claim unrun tests passed. Do not begin another feature until the current task has been tested, committed and pushed and the owner requests the next task.

## 7. Final implementation gate

Before declaring a task complete, verify that every change is necessary for the selected requirement, follows the existing architecture and structure, uses the approved stack, satisfies applicable acceptance criteria, and introduces no unrelated functionality. If any answer is no, correct the change or STOP for approval. The release-level Definition of Done in SRS Section 15 remains unchanged.
