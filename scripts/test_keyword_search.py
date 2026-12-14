from edi.infrastructure.database.session import SessionLocal
from edi.modules.retrieval.infrastructure.repositories.vector_search_repository import (
    VectorSearchRepository,
)

TEST_CASES = [
    "Will my insurance cover an accident if I was driving without a licence?",
    "What should I do before repairing my damaged vehicle?",
    "If I accidentally crash my car, will my insurance cover the repairs?",
]


def main():
    with SessionLocal() as session:
        repository = VectorSearchRepository(session)

        for question in TEST_CASES:
            print("\n" + "=" * 70)
            print(f"QUESTION: {question}")
            print("=" * 70)

            results = repository.search_keyword(
                query=question,
                limit=5,
            )

            for result in results:
                print(
                    f"\nRank: {result.semantic_rank}"
                    f" | Page: {result.page_number}"
                    f" | Chunk: {result.chunk_index}"
                    f" | Score: {result.similarity:.4f}"
                )
                print(f"Chunk ID: {result.id}")
                print(result.content[:500])


if __name__ == "__main__":
    main()