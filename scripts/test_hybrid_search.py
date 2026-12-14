from edi.infrastructure.database.session import SessionLocal
from edi.modules.ingestion.infrastructure.embeddings.sentence_transformer_provider import (
    SentenceTransformerProvider,
)
from edi.modules.retrieval.infrastructure.repositories.vector_search_repository import (
    VectorSearchRepository,
)
from edi.modules.retrieval.application.services.hybrid_search_service import (
    HybridSearchService,
)


TEST_CASES = [
    {
        "id": "motor-001",
        "question": "If I accidentally crash my car, will my insurance cover the repairs?",
    },
    {
        "id": "motor-002",
        "question": "Will my insurance cover an accident if I was driving without a licence?",
    },
    {
        "id": "motor-003",
        "question": "What should I do before repairing my damaged vehicle?",
    },
]


def main():
    embedding_provider = SentenceTransformerProvider()

    with SessionLocal() as session:
        repository = VectorSearchRepository(session)

        hybrid_search = HybridSearchService(
            repository=repository,
            embedding_provider=embedding_provider,
        )

        for case in TEST_CASES:
            print("\n" + "=" * 70)
            print(f"TEST CASE: {case['id']}")
            print("=" * 70)

            results = hybrid_search.search(
                question=case["question"],
                limit=5,
                candidate_limit=10,
            )

            for rank, chunk in enumerate(results, start=1):
                print(
                    f"\nRank: {rank}"
                    f" | Page: {chunk.page_number}"
                    f" | Chunk: {chunk.chunk_index}"
                )
                print(f"Chunk ID: {chunk.id}")
                print(chunk.content[:400])


if __name__ == "__main__":
    main()