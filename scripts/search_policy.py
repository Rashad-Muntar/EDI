
from edi.infrastructure.database.session import SessionLocal
from edi.modules.retrieval.application.services.semantic_search_service import (
    SemanticSearchService,
)


def main():
    question = (
        "If I accidentally crash my car, "
        "will my insurance cover the repairs?"
    )

    with SessionLocal() as session:
        search_service = SemanticSearchService(session)

        results = search_service.search(
            question=question,
            limit=5,
        )

        print(f"\nQuestion: {question}")
        print(f"Retrieved chunks: {len(results)}\n")

        for index, result in enumerate(results, start=1):
            print(f"--- Result {index} ---")
            print(f"Document: {result.filename}")
            print(f"Page: {result.page_number}")
            print(f"Chunk: {result.chunk_index}")

            if result.similarity is not None:
                print(f"Similarity: {result.similarity:.4f}")
                print(f"Semantic rank: {result.semantic_rank}")
                print("Source: Semantic match")
            else:
                print("Similarity: N/A")
                print("Source: Neighboring context")

            print(f"Content:\n{result.content}\n")


if __name__ == "__main__":
    main()
