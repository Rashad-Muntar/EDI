from __future__ import annotations

import json
import os
import uuid
from collections.abc import AsyncGenerator

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.errors import DependencyUnavailableError
from app.db.models import Base, Document, User
from app.modules.evaluation import runner, service
from app.modules.evaluation.dataset import DOCUMENTS, QUESTIONS, STRATEGIES
from app.modules.evaluation.runner import BenchmarkModel, execute_comparison
from app.modules.knowledge.gemini import GeminiAnswerModel
from app.modules.knowledge.model import GenerationUsage
from tests.integration.search_fixtures import add_indexed_document, login_headers


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    url = os.environ.get("EDI_SEARCH_TEST_DATABASE_URL")
    if not url:
        pytest.skip("EDI_SEARCH_TEST_DATABASE_URL must point to a migrated PostgreSQL test DB.")
    setup = create_async_engine(url)
    schema = f"evaluation_test_{uuid.uuid4().hex}"
    async with setup.begin() as conn:
        await conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine = create_async_engine(
        url, connect_args={"server_settings": {"search_path": f"{schema},public"}}
    )
    try:
        async with engine.begin() as conn:
            await conn.run_sync(lambda sync: Base.metadata.create_all(sync, checkfirst=False))
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session
    finally:
        await engine.dispose()
        async with setup.begin() as conn:
            await conn.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        await setup.dispose()


class FixtureModel(BenchmarkModel):
    def __init__(self, *, fail: bool = False) -> None:
        super().__init__("http://localhost:11434", "llama3.2:3b")
        self.fail = fail

    async def describe(self):
        return {"digest": "synthetic-test-profile", "quantization": "test"}

    async def loaded_memory(self):
        return {}

    async def select_evidence(self, input_json: str) -> list[int]:
        payload = json.loads(input_json)
        assert all("EXTERNAL_CORPUS_MARKER" not in row["text"] for row in payload["excerpts"])
        assert all(
            all(name not in row["text"] for name in ("Yew", "Zelkova"))
            for row in payload["excerpts"]
        )
        if self.fail:
            raise DependencyUnavailableError(code="ANSWER_MODEL_UNAVAILABLE")
        self.usage = GenerationUsage(20, 10, 30.0)
        expected = next(
            question.supporting
            for question in QUESTIONS
            if question.question == payload["question"]
        )
        return [
            row["id"]
            for row in payload["excerpts"]
            if any(label.passage in row["text"] for label in expected)
        ][:3]


@pytest.fixture
def mini_corpus(monkeypatch):
    documents = tuple(d for d in DOCUMENTS if d.id in {"alder", "birch", "yew"})
    questions = tuple(q for q in QUESTIONS if q.id in {"alder-1", "birch-2", "yew-1"})
    for module in (runner, service):
        monkeypatch.setattr(module, "DOCUMENTS", documents)
        monkeypatch.setattr(module, "QUESTIONS", questions)


async def test_repeatability_metrics_and_admin_boundary(
    client, db_session, seed_data, monkeypatch, mini_corpus
):
    org_a, org_b = seed_data["org_a"].id, seed_data["org_b"].id
    admin_id, password = seed_data["acme_admin"].id, seed_data["password"]
    await add_indexed_document(
        db_session,
        org_id=org_a,
        uploader_id=admin_id,
        name="unrelated.pdf",
        passage="Alder storm protection EXTERNAL_CORPUS_MARKER.",
    )
    admin = await login_headers(client, "admin@acme.example.com", password)
    beacon = await login_headers(client, "admin@beacon.example.com", password)
    employee = await login_headers(client, "emp@acme.example.com", password)
    platform_admin = await login_headers(client, "super@platform.example.com", password)
    a = f"/api/v1/organizations/{org_a}/evaluations"
    b = f"/api/v1/organizations/{org_b}/evaluations"
    dispatched = []
    monkeypatch.setattr(service, "publish_run", lambda org, run: dispatched.append((org, run)))
    assert (await client.get(f"{a}/dataset", headers=employee)).status_code == 403
    assert (await client.post(f"{a}/runs", headers=employee, json={})).status_code == 403
    assert (await client.get(f"{a}/dataset", headers=admin)).status_code == 403
    assert (await client.get(f"{a}/runs", headers=admin)).status_code == 403
    assert (await client.post(f"{a}/runs", headers=admin, json={})).status_code == 403
    assert (await client.get(f"{a}/runs", headers=platform_admin)).status_code == 200
    assert (
        await client.get(f"/api/v1/organizations/{org_a}/documents", headers=platform_admin)
    ).status_code == 404
    assert (await client.post(f"{a}/runs", headers=beacon, json={})).status_code == 403
    dataset = await client.get(f"{a}/dataset", headers=platform_admin)
    assert len(dataset.json()["questions"]) == 100
    assert (
        await client.post(f"{a}/runs", headers=platform_admin, json={"cutoffs": [0, 5]})
    ).status_code == 422

    async def run(fail=False):
        requested = await client.post(f"{a}/runs", headers=platform_admin, json={"cutoffs": [4, 1]})
        assert requested.status_code == 202, requested.text
        run_id = uuid.UUID(requested.json()["id"])
        assert dispatched[-1] == (org_a, run_id)
        duplicate = await client.post(f"{a}/runs", headers=platform_admin, json={})
        assert duplicate.status_code == 409
        url = f"{a}/runs/{run_id}"
        assert all(
            case["status"] == "pending"
            for case in (await client.get(url, headers=platform_admin)).json()["cases"]
        )
        assert (await client.get(f"{b}/runs/{run_id}", headers=platform_admin)).status_code == 404
        assert (await client.get(url, headers=admin)).status_code == 403
        assert (await client.get(url, headers=beacon)).status_code == 403
        assert (await client.get(url, headers=employee)).status_code == 403
        await db_session.rollback()
        await execute_comparison(
            db_session, db_session.bind, org_id=org_a, run_id=run_id, model=FixtureModel(fail=fail)
        )
        await execute_comparison(
            db_session, db_session.bind, org_id=org_a, run_id=run_id, model=FixtureModel(fail=fail)
        )
        report = await client.get(url, headers=platform_admin)
        assert report.status_code == 200
        assert await db_session.scalar(select(func.count()).select_from(Document)) == 1
        assert await db_session.scalar(
            select(func.count()).select_from(User).where(User.email.like("benchmark-reader-%"))
        ) == 0
        return report.json()

    first, second = await run(), await run()
    for report in (first, second):
        assert report["status"] == "completed" and len(report["cases"]) == 6, report
        assert set(report["summaries"]) == set(STRATEGIES)
        assert report["configuration"]["generation"]["digest"] == "synthetic-test-profile"
        assert (
            report["configuration"]["strategies"]["192-32"]["indexed_chunks"]
            < report["configuration"]["strategies"]["96-16"]["indexed_chunks"]
        )
        assert report["summaries"]["192-32"]["p95_latency_ms"] >= 0
        assert report["summaries"]["192-32"]["p95_retrieval_ms"] >= 0
        assert report["summaries"]["192-32"]["p95_generation_ms"] >= 0
        assert report["configuration"]["runner"]["question_concurrency"] == 1
        assert all(case["result"]["authorization_ok"] for case in report["cases"])
        for case in report["cases"]:
            assert case["result"]["input_tokens"] == 20
            result = case["result"]
            assert result["retrieval_ms"] >= result["query_embedding_ms"] >= 0
            assert result["retrieval_ms"] >= result["retrieval_database_ms"] >= 0
            assert result["answer_stage_ms"] >= result["evidence_preparation_ms"] >= 0
            assert result["answer_stage_ms"] >= result["generation_ms"] >= 0
            assert result["latency_ms"] == pytest.approx(
                result["retrieval_ms"] + result["answer_stage_ms"]
            )
            assert case["result"]["provider_cost_usd"] == 0
            if case["question_id"] == "yew-1":
                assert case["result"]["abstained"]
    assert first["configuration"] == second["configuration"]
    for one, two in zip(first["cases"], second["cases"], strict=True):
        for key in ("retrieval", "retrieved", "citations", "answer", "correct"):
            assert one["result"][key] == two["result"][key]

    failed = await run(fail=True)
    assert failed["status"] == "failed" and failed["failure_code"] == "NO_CASES_COMPLETED"
    assert len(failed["cases"]) == 6
    assert all(case["status"] == "failed" for case in failed["cases"])
    assert {case["result"]["failure_code"] for case in failed["cases"]} == {
        "ANSWER_MODEL_UNAVAILABLE"
    }
    assert (await client.get(f"{b}/runs", headers=platform_admin)).json() == []


async def test_playground_returns_ranked_synthetic_evidence(
    client, db_session, seed_data, test_settings, monkeypatch
):
    org = seed_data["org_a"].id
    password = seed_data["password"]
    await add_indexed_document(
        db_session, org_id=org, uploader_id=seed_data["acme_admin"].id,
        name="unrelated.pdf", passage="Alder storm protection EXTERNAL_CORPUS_MARKER.",
    )
    url = f"/api/v1/organizations/{org}/evaluations/playground"
    model = FixtureModel()

    async def select_evidence(_self, input_json):
        return await model.select_evidence(input_json)

    monkeypatch.setattr(GeminiAnswerModel, "select_evidence", select_evidence)
    platform = await login_headers(client, "super@platform.example.com", password)
    examples = await client.get(url, headers=platform)
    prompts = examples.json()
    assert examples.status_code == 200 and len(set(prompts)) == 10
    question = {"question": prompts[0]}
    for email in ("admin@acme.example.com", "emp@acme.example.com"):
        headers = await login_headers(client, email, password)
        assert (await client.get(url, headers=headers)).status_code == 403
        assert (await client.post(url, json=question, headers=headers)).status_code == 403
    assert (await client.post(url, json=question)).status_code == 401
    assert (await client.post(url, json={"question": " "}, headers=platform)).status_code == 422

    test_settings.gemini_api_key = None
    missing = await client.post(url, json=question, headers=platform)
    assert missing.status_code == 503
    assert missing.json()["error"]["code"] == "PLAYGROUND_GEMINI_NOT_CONFIGURED"
    test_settings.gemini_api_key = SecretStr("synthetic-test-key")

    answered = await client.post(url, json=question, headers=platform)
    assert answered.status_code == 200, answered.text
    result = answered.json()
    assert [chunk["rank"] for chunk in result["chunks"]] == [1, 2, 3, 4]
    assert all(chunk["chunk_position"] > 0 and chunk["passage"] for chunk in result["chunks"])
    assert any(chunk["filename"] == "alder.txt" for chunk in result["chunks"])
    assert result["response"]["status"] == "answered"
    assert result["response"]["citations"][0]["filename"] == "alder.txt"

    restricted = await client.post(url, json={"question": prompts[-1]}, headers=platform)
    assert restricted.status_code == 200, restricted.text
    assert restricted.json()["response"]["status"] == "insufficient_evidence"
    assert all(
        chunk["filename"] not in {"unrelated.pdf", "yew.txt", "zelkova.txt"}
        for chunk in [*result["chunks"], *restricted.json()["chunks"]]
    )
    assert await db_session.scalar(select(func.count()).select_from(Document)) == 1
    assert await db_session.scalar(
        select(func.count()).select_from(User).where(User.email.like("playground-reader-%"))
    ) == 0


async def test_live_evaluation_comparison(client, db_session, seed_data, monkeypatch, request):
    url = os.environ.get("EDI_TEST_OLLAMA_URL")
    if not url:
        pytest.skip("Set EDI_TEST_OLLAMA_URL to a local llama3.2:3b instance.")
    full = os.environ.get("EDI_FULL_EVALUATION") == "1"
    if not full:
        request.getfixturevalue("mini_corpus")
    monkeypatch.setattr(service, "publish_run", lambda *_: None)
    org_id = seed_data["org_a"].id
    platform_admin = await login_headers(
        client, "super@platform.example.com", seed_data["password"]
    )
    path = f"/api/v1/organizations/{org_id}/evaluations/runs"
    response = await client.post(path, headers=platform_admin, json={})
    assert response.status_code == 202, response.text
    run_id = uuid.UUID(response.json()["id"])
    await db_session.rollback()
    await execute_comparison(
        db_session,
        db_session.bind,
        org_id=org_id,
        run_id=run_id,
        model=BenchmarkModel(url, "llama3.2:3b"),
    )
    report = (await client.get(f"{path}/{run_id}", headers=platform_admin)).json()
    assert report["status"] == "completed", report
    assert len(report["cases"]) == (200 if full else 6)
    assert all(
        summary["completed"] == (100 if full else 3) for summary in report["summaries"].values()
    ), report
    assert report["configuration"]["generation"]["digest"]
    assert all(case["result"]["authorization_ok"] for case in report["cases"])
    assert all(summary["input_tokens"] > 0 for summary in report["summaries"].values())
    if full:
        print("Completed live comparison:", json.dumps(report["summaries"], sort_keys=True))


async def test_queue_failure_preserves_incomplete_cases(
    client, seed_data, monkeypatch, mini_corpus
):
    def unavailable(*_):
        raise ConnectionError("unavailable test broker")

    monkeypatch.setattr(service, "publish_run", unavailable)
    org_id = seed_data["org_a"].id
    platform_admin = await login_headers(
        client, "super@platform.example.com", seed_data["password"]
    )
    url = f"/api/v1/organizations/{org_id}/evaluations/runs"
    response = await client.post(url, headers=platform_admin, json={})
    assert response.status_code == 202
    report = (await client.get(f"{url}/{response.json()['id']}", headers=platform_admin)).json()
    assert report["status"] == "failed" and report["failure_code"] == "QUEUE_UNAVAILABLE"
    assert len(report["cases"]) == 6
    assert all(case["status"] == "pending" for case in report["cases"])
    assert "unavailable test broker" not in json.dumps(report)


async def test_full_corpus_retrieval_comparison(client, db_session, seed_data, monkeypatch):
    monkeypatch.setattr(service, "publish_run", lambda *_: None)
    org_id = seed_data["org_a"].id
    platform_admin = await login_headers(
        client, "super@platform.example.com", seed_data["password"]
    )
    url = f"/api/v1/organizations/{org_id}/evaluations/runs"
    queued = await client.post(url, headers=platform_admin, json={})
    assert queued.status_code == 202
    run_id = uuid.UUID(queued.json()["id"])
    await db_session.rollback()
    await execute_comparison(db_session, db_session.bind, org_id=org_id, run_id=run_id,
                             model=FixtureModel())
    report = (await client.get(f"{url}/{run_id}", headers=platform_admin)).json()
    assert report["status"] == "completed", report
    for strategy, summary in report["summaries"].items():
        cases = [case for case in report["cases"] if case["strategy"] == strategy]
        assert {case["question_id"] for case in cases} == {case.id for case in QUESTIONS}
        assert summary["completed"] == 100 and summary["authorization_ok"] == 1
        assert summary["failed"] == 0 and summary["pending"] == 0
    assert await db_session.scalar(select(func.count()).select_from(Document)) == 0
    print("Full-corpus retrieval comparison:", json.dumps({
        key: value["retrieval"] for key, value in report["summaries"].items()
    }, sort_keys=True))
