
from edi.infrastructure.database.session import SessionLocal

from edi.modules.retrieval.application.services.semantic_search_service import (
    SemanticSearchService,
)


QUESTIONS = [
    "Will my insurance cover an accident if I was driving without a licence?",
    "What should I do before repairing my damaged vehicle?",
]


def main():
    with SessionLocal() as session:
        search_service = SemanticSearchService(session)

        for question in QUESTIONS:
            print("\n" + "=" * 80)
            print(f"QUESTION: {question}")
            print("=" * 80)

            chunks = search_service.search(
                question=question,
                limit=5,
            )

            matches = [
                chunk for chunk in chunks
                if chunk.is_match
            ]

            for chunk in matches:
                print(f"\nPage: {chunk.page_number}")
                print(f"Chunk: {chunk.chunk_index}")
                print(f"Similarity: {chunk.similarity:.4f}")
                print("-" * 60)
                print(chunk.content)


if __name__ == "__main__":
    main()
