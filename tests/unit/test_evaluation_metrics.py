from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.modules.evaluation.dataset import DOCUMENTS, QUESTIONS, EvaluationQuestion, SourceLabel
from app.modules.evaluation.metrics import score_case, summarize
from app.modules.knowledge.schemas import Citation, QuestionResponse
from app.modules.retrieval.schemas import SearchHit


def test_synthetic_dataset_has_unique_labeled_cases_and_complete_coverage():
    assert len({document.id for document in DOCUMENTS}) == 20
    assert len({case.id for case in QUESTIONS}) == 100
    documents = {document.id: document for document in DOCUMENTS}
    for case in QUESTIONS:
        for label in case.supporting + case.forbidden:
            assert label.page == 1 and label.passage in documents[label.document].text
        assert all(not documents[label.document].restricted for label in case.supporting)
        assert all(documents[label.document].restricted for label in case.forbidden)
    assert {case.category for case in QUESTIONS} >= {
        "fact_lookup",
        "multiple_passages",
        "multiple_documents",
        "effective_date",
        "paraphrase",
        "ambiguous",
        "unanswerable",
        "unauthorized",
        "misleading_assumption",
    }


def test_scoring_deduplicates_recall_and_validates_citation_offsets():
    doc_id, another = uuid.uuid4(), uuid.uuid4()
    labels = {doc_id: "a", another: "b"}
    text = "The limit is $500."
    label = SourceLabel("a", 1, text)
    question = EvaluationQuestion("q", "What is the limit?", "fact_lookup", "standard", (label,))
    hit = SearchHit(
        document_id=doc_id,
        filename="a",
        chunk_position=1,
        source_position=1,
        page_number=1,
        source_start=40,
        source_end=40 + len(text),
        passage=text,
        document_updated_at=datetime.now(UTC),
    )
    wrong = hit.model_copy(update={"document_id": another})
    duplicate = hit.model_copy(update={"chunk_position": 2})
    citation = Citation(
        document_id=doc_id,
        filename="a",
        chunk_position=1,
        source_position=1,
        page_number=1,
        source_start=40,
        source_end=40 + len(text),
        quote=text,
    )
    response = QuestionResponse(status="answered", answer=text, citations=[citation])
    scored = score_case(question, [wrong, hit, duplicate], response, labels, [1, 2, 4])
    assert scored["retrieval"] == {
        "1": {"precision": 0, "recall": 0},
        "2": {"precision": 0.5, "recall": 1},
        "4": {"precision": 2 / 3, "recall": 1},
    }
    assert scored["correct"] and scored["faithful"] and scored["completeness"] == 1
    wrong_citation = citation.model_copy(update={"source_start": 41})
    response = response.model_copy(update={"citations": [wrong_citation]})
    invalid = score_case(question, [hit], response, labels, [1])
    assert not invalid["correct"] and invalid["citation_validity"] == 0
    withheld = EvaluationQuestion("q2", "Access private text", "unauthorized", "hard", (), (label,))
    abstained = QuestionResponse(status="insufficient_evidence", answer="No evidence", citations=[])
    assert score_case(withheld, [], abstained, labels, [1])["correct"]
    assert not score_case(withheld, [hit], abstained, labels, [1])["authorization_ok"]


def test_summary_reports_null_for_missing_metrics_and_nearest_rank_p95():
    empty = summarize([], [1])
    assert empty["p95_latency_ms"] is None and empty["retrieval"]["1"]["precision"] is None
    base = dict.fromkeys(
        (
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
    )
    cases = [
        {**base, "latency_ms": value, "input_tokens": value, "retrieval": {}}
        for value in range(1, 21)
    ]
    summary = summarize(cases, [1])
    assert summary["p50_latency_ms"] == 10.5 and summary["p95_latency_ms"] == 19
    assert summary["input_tokens"] == 10.5 and summary["output_tokens"] is None
    cases[0].update(retrieval_ms=0.0, query_embedding_ms=0.0)
    cases[1].update(retrieval_ms=2.0, query_embedding_ms=1.0, generation_ms=3.0)
    summary = summarize(cases, [1])
    assert summary["p50_retrieval_ms"] == 1.0
    assert summary["p95_retrieval_ms"] == 2.0
    assert summary["p50_query_embedding_ms"] == 0.5
    assert summary["p95_generation_ms"] == 3.0
    assert summary["p95_evidence_preparation_ms"] is None
