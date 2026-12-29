from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select, update

from app.modules.ingestion.models import DocumentChunk, ExtractedPage
from app.modules.knowledge import router as knowledge_router
from app.modules.knowledge.models import ConversationTurn, MessageEvidence
from tests.integration import search_fixtures
from tests.integration.search_fixtures import add_indexed_document, login_headers

db_session = search_fixtures.postgres_search_session

QUESTION = "What does the policy say about hail damage?"
FIRST = "Hail damage to a roof is covered."
SECOND = "The deductible for hail damage is $750."


class EvidenceModel:
    def __init__(self) -> None:
        self.calls = 0

    async def select_evidence(self, input_json: str) -> list[int]:
        self.calls += 1
        excerpts = json.loads(input_json)["excerpts"]
        return [excerpt["id"] for excerpt in excerpts if excerpt["text"] in {FIRST, SECOND}]


@pytest.fixture
def model(monkeypatch):
    adapter = EvidenceModel()
    monkeypatch.setattr(knowledge_router, "OllamaAnswerModel", lambda *_: adapter)
    return adapter


async def _new_conversation(client, org_id, headers) -> str:
    url = f"/api/v1/organizations/{org_id}/conversations"
    response = await client.post(url, headers=headers)
    assert response.status_code == 201, response.text
    return f"{url}/{response.json()['id']}"


async def _save_question(client, path, headers, question=QUESTION) -> dict:
    response = await client.post(f"{path}/questions", headers=headers, json={"question": question})
    assert response.status_code == 201, response.text
    return response.json()


async def test_history_owner_and_tenant_are_required_to_list_read_or_append(
    client, db_session, seed_data, model
):
    org_a, org_b = seed_data["org_a"].id, seed_data["org_b"].id
    owner = seed_data["multi_user"].id
    password = seed_data["password"]
    await add_indexed_document(
        db_session, org_id=org_a, uploader_id=owner, name="policy.pdf", passage=FIRST
    )
    multi = await login_headers(client, "multi@both.example.com", password)
    acme_admin = await login_headers(client, "admin@acme.example.com", password)
    employee = await login_headers(client, "emp@acme.example.com", password)
    super_admin = await login_headers(client, "super@platform.example.com", password)
    path = await _new_conversation(client, org_a, multi)
    saved = await _save_question(client, path, multi)
    assert saved["response"]["answer"] == FIRST
    history = await client.get(path, headers=multi)
    assert history.json()["items"] == [saved]

    org_a_list = f"/api/v1/organizations/{org_a}/conversations"
    org_b_list = f"/api/v1/organizations/{org_b}/conversations"
    assert [
        item["id"] for item in (await client.get(org_a_list, headers=multi)).json()["items"]
    ] == [path.rsplit("/", 1)[-1]]
    assert (await client.get(org_a_list, headers=acme_admin)).json()["items"] == []
    assert (await client.get(org_b_list, headers=multi)).json()["items"] == []
    foreign_path = f"{org_b_list}/{path.rsplit('/', 1)[-1]}"
    for url, headers in (
        (path, acme_admin),
        (path, employee),
        (path, super_admin),
        (foreign_path, multi),
        (foreign_path, employee),
    ):
        assert (await client.get(url, headers=headers)).status_code == 404
        response = await client.post(
            f"{url}/questions", headers=headers, json={"question": QUESTION}
        )
        assert response.status_code == 404
        assert QUESTION not in response.text and FIRST not in response.text
    assert model.calls == 1
    assert (await client.get(path)).status_code == 401


@pytest.mark.parametrize("source_change", ["revoke", "delete", "edit"])
async def test_any_lost_source_hides_the_entire_saved_answer(
    client, db_session, seed_data, model, source_change
):
    org_id = seed_data["org_a"].id
    admin_id, employee_id = seed_data["acme_admin"].id, seed_data["acme_employee"].id
    password = seed_data["password"]
    first = await add_indexed_document(
        db_session, org_id=org_id, uploader_id=employee_id, name="cover.pdf", passage=FIRST
    )
    second = await add_indexed_document(
        db_session,
        org_id=org_id,
        uploader_id=admin_id,
        name="deductible.docx",
        passage=SECOND,
        page_number=None,
    )
    admin = await login_headers(client, "admin@acme.example.com", password)
    employee = await login_headers(client, "emp@acme.example.com", password)
    document_path = f"/api/v1/organizations/{org_id}/documents/{second}"
    grant = f"{document_path}/permissions/{employee_id}"
    assert (await client.put(grant, headers=admin)).status_code == 204
    path = await _new_conversation(client, org_id, employee)

    saved = await _save_question(client, path, employee)
    citations = saved["response"]["citations"]
    assert {citation["document_id"] for citation in citations} == {str(first), str(second)}
    assert {citation["page_number"] for citation in citations} == {7, None}
    assert (await client.get(path, headers=employee)).json()["items"] == [saved]
    turn_id = uuid.UUID(saved["id"])
    refs = (
        await db_session.scalars(
            select(MessageEvidence)
            .where(MessageEvidence.turn_id == turn_id)
            .order_by(MessageEvidence.position)
        )
    ).all()
    assert [
        (ref.document_id, ref.chunk_position, ref.quote_start, ref.quote_end) for ref in refs
    ] == [
        (uuid.UUID(c["document_id"]), c["chunk_position"], c["source_start"], c["source_end"])
        for c in citations
    ]

    if source_change == "revoke":
        assert (await client.delete(grant, headers=admin)).status_code == 204
    elif source_change == "delete":
        assert (await client.delete(document_path, headers=admin)).status_code == 204
    else:
        edited = SECOND.replace("$750", "$900")
        for table in (DocumentChunk, ExtractedPage):
            await db_session.execute(
                update(table)
                .where(table.organization_id == org_id, table.document_id == second)
                .values(text=edited)
            )
        await db_session.commit()

    history = await client.get(path, headers=employee)
    assert history.status_code == 200
    assert history.json()["items"] == [{**saved, "response": None}]
    for sensitive in (FIRST, SECOND, str(first), str(second), "cover.pdf", "deductible.docx"):
        assert sensitive not in history.text
    stored = await db_session.get(ConversationTurn, turn_id)
    assert stored is not None and stored.answer_status == "answered" and stored.evidence_count == 2
    assert (
        len(
            (
                await db_session.scalars(
                    select(MessageEvidence).where(MessageEvidence.turn_id == turn_id)
                )
            ).all()
        )
        == 2
    )

    if source_change == "revoke":
        assert (await client.put(grant, headers=admin)).status_code == 204
        assert (await client.get(path, headers=employee)).json()["items"] == [saved]


async def test_history_saves_abstentions_and_paginates(client, seed_data, model):
    org_id = seed_data["org_a"].id
    employee = await login_headers(client, "emp@acme.example.com", seed_data["password"])
    path = await _new_conversation(client, org_id, employee)
    first = await _save_question(client, path, employee)
    second = await _save_question(client, path, employee, "What is the warranty period?")
    assert first["response"]["status"] == "insufficient_evidence"
    assert second["response"]["citations"] == []
    newest = await client.get(path, headers=employee, params={"limit": 1})
    older = await client.get(path, headers=employee, params={"limit": 1, "offset": 1})
    assert newest.json()["items"] == [second]
    assert older.json()["items"] == [first]
    assert model.calls == 0
