
import json
from pathlib import Path

from edi.infrastructure.database.session import SessionLocal
from edi.modules.retrieval.application.services.semantic_search_service import (
    SemanticSearchService,
)


TEST_CASES_PATH = Path("dataset/evaluation/rag_test_cases.json")
TOP_K = 5


def load_test_cases() -> list[dict]:
    with TEST_CASES_PATH.open("r", encoding="utf-8") as file:
        return json.load(file)


def evaluate_retrieval(
    search_service: SemanticSearchService,
    test_case: dict,
) -> dict:
    expected_ids = set(test_case["expected_chunk_ids"])

    chunks = search_service.search(
        question=test_case["question"],
        limit=TOP_K,
    )

    # Evaluate original semantic matches only.
    matches = sorted(
        [chunk for chunk in chunks if chunk.is_match],
        key=lambda chunk: chunk.semantic_rank or float("inf"),
    )[:TOP_K]

    retrieved_ids = {str(chunk.id) for chunk in matches}

    relevant_retrieved = retrieved_ids.intersection(expected_ids)

    precision = len(relevant_retrieved) / TOP_K
    recall = len(relevant_retrieved) / len(expected_ids)

    relevant_ranks = [
        chunk.semantic_rank
        for chunk in matches
        if str(chunk.id) in expected_ids
        and chunk.semantic_rank is not None
    ]

    mrr = (
        1 / min(relevant_ranks)
        if relevant_ranks
        else 0.0
    )

    return {
        "id": test_case["id"],
        "expected_chunks": sorted(expected_ids),
        "retrieved_chunks": [str(chunk.id) for chunk in matches],
        "matched_chunks": sorted(relevant_retrieved),
        "missing_chunks": sorted(expected_ids - retrieved_ids),
        "precision": precision,
        "recall": recall,
        "mrr": mrr,
    }


def main():
    test_cases = load_test_cases()
    results = []

    with SessionLocal() as session:
        search_service = SemanticSearchService(session)

        for test_case in test_cases:
            result = evaluate_retrieval(search_service, test_case)
            results.append(result)

            print(f"\n{'=' * 60}")
            print(f"TEST CASE: {result['id']}")
            print(f"{'=' * 60}")

            print(f"Expected chunks: {result['expected_chunks']}")
            print(f"Retrieved chunks: {result['retrieved_chunks']}")
            print(f"Matched chunks: {result['matched_chunks']}")
            print(f"Missing chunks: {result['missing_chunks']}")

            print(f"Precision@{TOP_K}: {result['precision']:.2f}")
            print(f"Recall@{TOP_K}: {result['recall']:.2f}")
            print(f"MRR: {result['mrr']:.2f}")

    print(f"\n{'=' * 60}")
    print("OVERALL RETRIEVAL PERFORMANCE")
    print(f"{'=' * 60}")

    count = len(results)

    if count:
        print(
            f"Average Precision@{TOP_K}: "
            f"{sum(r['precision'] for r in results) / count:.2f}"
        )
        print(
            f"Average Recall@{TOP_K}: "
            f"{sum(r['recall'] for r in results) / count:.2f}"
        )
        print(
            f"Mean Reciprocal Rank: "
            f"{sum(r['mrr'] for r in results) / count:.2f}"
        )


if __name__ == "__main__":
    main()
