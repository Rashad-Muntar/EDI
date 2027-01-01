from __future__ import annotations

import gzip
import json
import uuid
from pathlib import Path

from pydantic import BaseModel, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DependencyUnavailableError, ForbiddenError
from app.modules.auth.service import AuthContext, build_auth_context
from app.modules.evaluation.corpus import _index_documents, index_corpus
from app.modules.evaluation.dataset import DATASET_DIGEST, DOCUMENTS, QUESTIONS, STRATEGIES
from app.modules.evaluation.gemini import GeminiPlaygroundModel
from app.modules.evaluation.service import evaluation_admin_is_active, require_evaluation_admin
from app.modules.ingestion.indexing import INDEX_PROFILE, ChunkSource, IndexedChunk
from app.modules.knowledge.schemas import QuestionResponse
from app.modules.knowledge.service import EVIDENCE_LIMIT, answer_from_hits
from app.modules.organizations.models import OrganizationMembership
from app.modules.retrieval.schemas import SearchHit, SearchRequest
from app.modules.retrieval.service import search_documents
from app.modules.users.models import User

STRATEGY = "192-32"
INDEX_FILE = Path(__file__).with_name("playground_index.json.gz")
PROMPT_IDS = (
    "alder-1", "alder-2", "birch-3", "cedar-4", "dogwood-5", "cedar-5", "alder-5",
    "birch-5", "maple-1", "yew-5",
)


class PlaygroundChunk(SearchHit):
    rank: int


class PlaygroundResult(BaseModel):
    chunks: list[PlaygroundChunk]
    response: QuestionResponse


def example_prompts() -> list[str]:
    prompts = {question.id: question.question for question in QUESTIONS}
    return [prompts[key] for key in PROMPT_IDS]


def _read_index() -> list[list[IndexedChunk]]:
    try:
        payload = json.loads(gzip.decompress(INDEX_FILE.read_bytes()))
        if (
            payload["dataset"] != DATASET_DIGEST
            or tuple(payload["profile"]) != INDEX_PROFILE
            or payload["strategy"] != STRATEGY
        ):
            raise ValueError
        return [
            [
                IndexedChunk(ChunkSource(1, start, end, doc.text[start:end]), vector)
                for start, end, vector in chunks
            ]
            for doc, chunks in zip(DOCUMENTS, payload["chunks"], strict=True)
        ]
    except (OSError, EOFError, ValueError, KeyError, TypeError):
        raise DependencyUnavailableError(
            "The synthetic playground index is unavailable.", code="PLAYGROUND_INDEX_UNAVAILABLE"
        ) from None


async def ask_playground(
    db: AsyncSession, *, actor: AuthContext, org_id: uuid.UUID, question: str,
    api_key: SecretStr | None,
) -> PlaygroundResult:
    await require_evaluation_admin(db, actor, org_id)
    if api_key is None or not api_key.get_secret_value().strip():
        raise DependencyUnavailableError(
            "Set GEMINI_API_KEY in the backend to run the RAG playground.",
            code="PLAYGROUND_GEMINI_NOT_CONFIGURED",
        )
    model = GeminiPlaygroundModel(api_key)
    indexed = _read_index()
    reader_id = uuid.uuid4()
    size, overlap = STRATEGIES[STRATEGY]
    try:
        async with AsyncSession(
            await db.connection(), expire_on_commit=False, join_transaction_mode="create_savepoint"
        ) as corpus_db:
            reader = User(
                id=reader_id,
                full_name="Synthetic playground reader",
                email=f"playground-reader-{reader_id.hex}@example.invalid",
                password_hash="unusable",
            )
            corpus_db.add(
                OrganizationMembership(organization_id=org_id, user=reader, role="employee")
            )
            await corpus_db.flush()
            labels, _ = await index_corpus(
                corpus_db, org_id=org_id, user_id=reader_id, documents=DOCUMENTS, size=size,
                overlap=overlap, indexed=indexed, namespace=reader_id,
            )
            synthetic_actor = await build_auth_context(
                corpus_db, user=reader, session_id=actor.session_id, active_org_id=org_id
            )
            hits = await search_documents(
                corpus_db, actor=synthetic_actor, org_id=org_id, document_ids=frozenset(labels),
                request=SearchRequest(query=question, limit=EVIDENCE_LIMIT),
            )
            restricted = {document.id for document in DOCUMENTS if document.restricted}
            if any(
                hit.document_id not in labels or labels[hit.document_id] in restricted
                for hit in hits
            ):
                raise ForbiddenError(code="EVALUATION_SOURCE_SCOPE_VIOLATION")
            grounded = await answer_from_hits(
                corpus_db, actor=synthetic_actor, org_id=org_id, question=question,
                model=model, hits=hits,
            )
    finally:
        await db.rollback()

    if not await evaluation_admin_is_active(db, actor.user_id, org_id):
        raise ForbiddenError(code="SUPER_ADMIN_REQUIRED")
    return PlaygroundResult(
        chunks=[
            PlaygroundChunk.model_validate({
                **hit.model_dump(), "document_updated_at": hit.document_updated_at, "rank": rank
            })
            for rank, hit in enumerate(hits, start=1)
        ],
        response=grounded.response,
    )


if __name__ == "__main__":
    indexed = _index_documents(DOCUMENTS, *STRATEGIES[STRATEGY])
    payload = {
        "dataset": DATASET_DIGEST,
        "profile": INDEX_PROFILE,
        "strategy": STRATEGY,
        "chunks": [
            [[chunk.source.start, chunk.source.end, chunk.embedding] for chunk in chunks]
            for chunks in indexed
        ],
    }
    encoded = json.dumps(payload, separators=(",", ":")).encode()
    INDEX_FILE.write_bytes(gzip.compress(encoded, mtime=0))
