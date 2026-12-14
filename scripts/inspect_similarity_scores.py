
from edi.infrastructure.database.session import SessionLocal

from edi.modules.ingestion.infrastructure.embeddings.sentence_transformer_provider import (
    SentenceTransformerProvider,
)
from edi.modules.retrieval.infrastructure.repositories.vector_search_repository import (
    VectorSearchRepository,
)


TEST_CASES = [
    {
        "id": "motor-001",
        "question": "If I accidentally crash my car, will my insurance cover the repairs?",
        "expected_chunks": [
            "dbb0417c-4e7a-4846-86c0-cf0e9f29309a",
            "cc6128b4-44d1-48f3-93ce-d16da3ccb0d3",
            "8684b92b-8010-4310-8b39-394587bfc74d",
        ],
    },
    {
        "id": "motor-002",
        "question": "Will my insurance cover an accident if I was driving without a licence?",
        "expected_chunks": [
            "75890b64-7559-47f9-a2a3-c2512c707e52",
        ],
    },
    {
        "id": "motor-003",
        "question": "What should I do before repairing my damaged vehicle?",
        "expected_chunks": [
            "cc6128b4-44d1-48f3-93ce-d16da3ccb0d3",
            "8684b92b-8010-4310-8b39-394587bfc74d",
            "6886731c-017e-4c9c-a514-4ab5003516bd",
        ],
    },
]


def main():
    embedding_provider = SentenceTransformerProvider()

    with SessionLocal() as session:
        repository = VectorSearchRepository(session)

        for test_case in TEST_CASES:
            query_embedding = embedding_provider.embed_text(
                test_case["question"]
            )

            results = repository.search(
                query_embedding=query_embedding,
                limit=10,
            )

            expected_ids = set(test_case["expected_chunks"])

            print("\n" + "=" * 80)
            print(f"TEST CASE: {test_case['id']}")
            print("=" * 80)

            for result in results:
                relevant = str(result.id) in expected_ids

                print(
                    f"\nRank: {result.semantic_rank}"
                    f" | Similarity: {result.similarity:.4f}"
                    f" | Relevant: {'YES' if relevant else 'NO'}"
                )

                print(
                    f"Page: {result.page_number}"
                    f" | Chunk: {result.chunk_index}"
                )

                print(f"Chunk ID: {result.id}")
                print("-" * 60)
                print(result.content[:500])


if __name__ == "__main__":
    main()
