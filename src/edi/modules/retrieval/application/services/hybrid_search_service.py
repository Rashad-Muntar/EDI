from collections import defaultdict

from edi.modules.ingestion.infrastructure.embeddings.sentence_transformer_provider import (
    SentenceTransformerProvider,
)
from edi.modules.retrieval.infrastructure.repositories.vector_search_repository import (
    VectorSearchRepository,
)


class HybridSearchService:
    RRF_K = 60

    def __init__(
        self,
        repository: VectorSearchRepository,
        embedding_provider: SentenceTransformerProvider,
    ):
        self.repository = repository
        self.embedding_provider = embedding_provider

    def search(
        self,
        question: str,
        limit: int = 5,
        candidate_limit: int = 10,
    ):
        if not question.strip():
            raise ValueError("Question cannot be empty.")

        if limit <= 0 or candidate_limit <= 0:
            raise ValueError("Search limits must be greater than zero.")

        # 1. Semantic retrieval
        query_embedding = self.embedding_provider.embed_text(question)

        semantic_results = self.repository.search(
            query_embedding=query_embedding,
            limit=candidate_limit,
        )

        # 2. Keyword retrieval
        keyword_results = self.repository.search_keyword(
            query=question,
            limit=candidate_limit,
        )

        # 3. Calculate RRF scores
        scores = defaultdict(float)
        chunks = {}

        for results in (semantic_results, keyword_results):
            for rank, chunk in enumerate(results, start=1):
                scores[chunk.id] += 1 / (self.RRF_K + rank)
                chunks[chunk.id] = chunk

        # 4. Return chunks ordered by combined ranking
        ranked_ids = sorted(
            scores,
            key=lambda chunk_id: scores[chunk_id],
            reverse=True,
        )

        return [
            chunks[chunk_id]
            for chunk_id in ranked_ids[:limit]
        ]