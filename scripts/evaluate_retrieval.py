
import json
from pathlib import Path
from collections import defaultdict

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


DATASET_PATH = Path("dataset/evaluation/rag_test_cases.json")

TOP_K = 5
CANDIDATE_LIMIT = 10


def calculate_metrics(results, expected_chunk_ids):
    expected = set(expected_chunk_ids)

    retrieved_ids = [str(chunk.id) for chunk in results]

    relevant = [
        chunk_id for chunk_id in retrieved_ids
        if chunk_id in expected
    ]

    precision = len(relevant) / TOP_K

    recall = (
        len(set(relevant)) / len(expected)
        if expected else 0.0
    )

    reciprocal_rank = 0.0

    for rank, chunk_id in enumerate(retrieved_ids, start=1):
        if chunk_id in expected:
            reciprocal_rank = 1 / rank
            break

    return {
        "precision": precision,
        "recall": recall,
        "mrr": reciprocal_rank,
        "relevant_count": len(set(relevant)),
    }


def evaluate_method(name, results, expected_ids):
    metrics = calculate_metrics(results, expected_ids)

    print(f"\n{name}")
    print("-" * 55)

    for rank, chunk in enumerate(results, start=1):
        relevant = str(chunk.id) in expected_ids

        print(
            f"Rank {rank} | "
            f"Page {chunk.page_number} | "
            f"Chunk {chunk.chunk_index} | "
            f"Relevant: {relevant} | "
            f"ID: {chunk.id}"
        )

    print(f"Precision@{TOP_K}: {metrics['precision']:.2f}")
    print(f"Recall@{TOP_K}:    {metrics['recall']:.2f}")
    print(f"MRR:               {metrics['mrr']:.2f}")

    return metrics


def main():
    with DATASET_PATH.open("r", encoding="utf-8") as file:
        test_cases = json.load(file)

    embedding_provider = SentenceTransformerProvider()

    totals = defaultdict(list)

    with SessionLocal() as session:
        repository = VectorSearchRepository(session)

        hybrid_service = HybridSearchService(
            repository=repository,
            embedding_provider=embedding_provider,
        )

        for case in test_cases:
            case_id = case["id"]
            question = case["question"]
            expected_ids = set(case["expected_chunk_ids"])

            print("\n" + "=" * 70)
            print(f"TEST CASE: {case_id}")
            print("=" * 70)
            print(f"Question: {question}")

            # 1. Raw semantic retrieval
            query_embedding = embedding_provider.embed_text(question)

            semantic_results = repository.search(
                query_embedding=query_embedding,
                limit=TOP_K,
            )

            # 2. Raw keyword retrieval
            keyword_results = repository.search_keyword(
                query=question,
                limit=TOP_K,
            )

            # 3. Hybrid retrieval using RRF
            hybrid_results = hybrid_service.search(
                question=question,
                limit=TOP_K,
                candidate_limit=CANDIDATE_LIMIT,
            )

            methods = {
                "SEMANTIC": semantic_results,
                "KEYWORD": keyword_results,
                "HYBRID": hybrid_results,
            }

            for method_name, results in methods.items():
                metrics = evaluate_method(
                    method_name,
                    results,
                    expected_ids,
                )

                totals[method_name].append(metrics)

    # Overall macro averages
    print("\n\n" + "=" * 70)
    print("OVERALL RETRIEVAL EVALUATION")
    print("=" * 70)

    print(
        f"{'Method':<15}"
        f"{'Precision@5':<18}"
        f"{'Recall@5':<15}"
        f"{'MRR':<10}"
    )

    print("-" * 58)

    for method_name, metrics_list in totals.items():
        avg_precision = sum(
            item["precision"] for item in metrics_list
        ) / len(metrics_list)

        avg_recall = sum(
            item["recall"] for item in metrics_list
        ) / len(metrics_list)

        avg_mrr = sum(
            item["mrr"] for item in metrics_list
        ) / len(metrics_list)

        print(
            f"{method_name:<15}"
            f"{avg_precision:<18.3f}"
            f"{avg_recall:<15.3f}"
            f"{avg_mrr:<10.3f}"
        )


if __name__ == "__main__":
    main()
