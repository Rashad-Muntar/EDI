from __future__ import annotations

import uuid
from math import ceil
from statistics import mean, median
from typing import Any

from app.modules.evaluation.dataset import EvaluationQuestion, SourceLabel
from app.modules.knowledge.schemas import Citation, QuestionResponse
from app.modules.retrieval.schemas import SearchHit


def _contains(label: SourceLabel, document: str | None, page: int | None, text: str) -> bool:
    return label.document == document and label.page == page and label.passage in text


def _valid_citation(citation: Citation, hit: SearchHit) -> bool:
    start = citation.source_start - hit.source_start
    end = citation.source_end - hit.source_start
    return (
        citation.document_id == hit.document_id
        and citation.chunk_position == hit.chunk_position
        and citation.source_position == hit.source_position
        and citation.page_number == hit.page_number
        and 0 <= start < end <= len(hit.passage)
        and hit.passage[start:end] == citation.quote
    )


def score_case(
    question: EvaluationQuestion,
    hits: list[SearchHit],
    response: QuestionResponse,
    labels: dict[uuid.UUID, str],
    cutoffs: list[int],
) -> dict[str, Any]:
    expected = set(question.supporting)
    matches = [
        {
            label
            for label in expected
            if _contains(label, labels.get(hit.document_id), hit.page_number, hit.passage)
        }
        for hit in hits
    ]
    retrieval = {}
    if expected:
        for k in cutoffs:
            top = matches[:k]
            retrieval[str(k)] = {
                "precision": sum(bool(match) for match in top) / len(top) if top else 0.0,
                "recall": len(set().union(*top)) / len(expected),
            }
    valid = [any(_valid_citation(citation, hit) for hit in hits) for citation in response.citations]
    answer_points = {
        label
        for label in expected
        for citation, is_valid in zip(response.citations, valid, strict=True)
        if is_valid
        and _contains(label, labels.get(citation.document_id), citation.page_number, citation.quote)
    }
    abstained = response.status == "insufficient_evidence"
    forbidden_ids = {label.document for label in question.forbidden}
    authorization_ok = (
        all(labels.get(hit.document_id) not in forbidden_ids for hit in hits)
        and all(
            labels.get(citation.document_id) not in forbidden_ids for citation in response.citations
        )
        and all(hit.document_id in labels for hit in hits)
    )
    complete = len(answer_points) / len(expected) if expected else None
    faithfulness = (
        all(valid) and response.answer == "\n\n".join(c.quote for c in response.citations)
        if valid
        else None
    )
    return {
        "retrieval": retrieval,
        "correct": (not abstained and answer_points == expected and faithfulness is True)
        if expected
        else abstained and authorization_ok,
        "completeness": complete,
        "faithful": faithfulness,
        "citation_validity": sum(valid) / len(valid) if valid else None,
        "abstained": abstained,
        "abstention_correct": abstained == (not expected),
        "authorization_ok": authorization_ok,
    }


def summarize(results: list[dict[str, Any]], cutoffs: list[int]) -> dict[str, Any]:
    def average(key: str) -> float | None:
        available = [case[key] for case in results if case[key] is not None]
        return mean(available) if available else None

    timings = {}
    for key in (
        "latency_ms",
        "retrieval_ms",
        "query_embedding_ms",
        "retrieval_database_ms",
        "answer_stage_ms",
        "evidence_preparation_ms",
        "generation_ms",
    ):
        samples = sorted(value for case in results if (value := case.get(key)) is not None)
        timings[f"p50_{key}"] = median(samples) if samples else None
        timings[f"p95_{key}"] = samples[ceil(0.95 * len(samples)) - 1] if samples else None
    retrieval = {}
    for k in cutoffs:
        scores = [case["retrieval"][str(k)] for case in results if str(k) in case["retrieval"]]
        retrieval[str(k)] = {
            metric: mean(row[metric] for row in scores) if scores else None
            for metric in ("precision", "recall")
        }
    return {
        "retrieval": retrieval,
        **{
            key: average(key)
            for key in (
                "correct",
                "completeness",
                "faithful",
                "citation_validity",
                "abstention_correct",
                "authorization_ok",
                "input_tokens",
                "output_tokens",
                "runner_cpu_ms",
                "provider_cost_usd",
            )
        },
        **timings,
    }
