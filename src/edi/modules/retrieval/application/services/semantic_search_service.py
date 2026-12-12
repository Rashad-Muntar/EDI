
from sqlalchemy.orm import Session

from edi.modules.ingestion.infrastructure.embeddings.sentence_transformer_provider import (
    SentenceTransformerProvider,
)
from edi.modules.retrieval.infrastructure.repositories.vector_search_repository import (
    VectorSearchRepository,
)


class SemanticSearchService:

    def __init__(
        self,
        session: Session,
        embedding_provider: SentenceTransformerProvider | None = None,
    ):
        self.repository = VectorSearchRepository(session)
        self.embedding_provider = (
            embedding_provider or SentenceTransformerProvider()
        )

    def search(self, question: str, limit: int = 5) -> list[dict]:
        if not question.strip():
            raise ValueError("Search question cannot be empty.")

        query_embedding = self.embedding_provider.embed_text(question)

        results = self.repository.search(
            query_embedding=query_embedding,
            limit=limit,
        )

        return self.repository.expand_with_neighbors(
            results=results,
            window=1,
        )

