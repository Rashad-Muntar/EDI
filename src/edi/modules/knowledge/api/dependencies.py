
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from edi.infrastructure.database.session import get_db_session
from edi.modules.ingestion.infrastructure.embeddings.sentence_transformer_provider import (
    SentenceTransformerProvider,
)
from edi.modules.knowledge.application.services.answer_generation_service import (
    AnswerGenerationService,
)
from edi.modules.knowledge.application.services.question_answering_service import (
    QuestionAnsweringService,
)
from edi.modules.knowledge.infrastructure.providers.ollama_provider import (
    OllamaProvider,
)
from edi.modules.retrieval.application.services.context_assembly_service import (
    ContextAssemblyService,
)
from edi.modules.retrieval.application.services.semantic_search_service import (
    SemanticSearchService,
)


@lru_cache(maxsize=1)
def get_embedding_provider() -> SentenceTransformerProvider:
    """Reuse one embedding model instance across requests."""
    return SentenceTransformerProvider()


def get_question_answering_service(
    session: Annotated[Session, Depends(get_db_session)],
) -> QuestionAnsweringService:
    embedding_provider = get_embedding_provider()

    semantic_search_service = SemanticSearchService(
        session=session,
        embedding_provider=embedding_provider,
    )

    context_assembly_service = ContextAssemblyService()

    answer_generation_service = AnswerGenerationService(
        llm_provider=OllamaProvider(),
    )

    return QuestionAnsweringService(
        semantic_search_service=semantic_search_service,
        context_assembly_service=context_assembly_service,
        answer_generation_service=answer_generation_service,
    )
