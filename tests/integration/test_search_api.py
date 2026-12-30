from __future__ import annotations

import pytest

from app.modules.documents.models.document import DocumentStatus
from app.modules.ingestion.indexing import IndexingError
from app.modules.retrieval import service as retrieval
from tests.integration import search_fixtures
from tests.integration.search_fixtures import (
    add_indexed_document,
    login_headers,
)

db_session = search_fixtures.postgres_search_session


@pytest.mark.parametrize("mode", ["keyword", "semantic", "hybrid"])
async def test_search_modes_isolate_tenants_and_apply_live_permissions(
    mode, client, db_session, seed_data
) -> None:
    org_a, org_b = seed_data["org_a"].id, seed_data["org_b"].id
    admin_id = seed_data["acme_admin"].id
    employee_id = seed_data["acme_employee"].id
    multi_id = seed_data["multi_user"].id
    password = seed_data["password"]
    passage = "The hailstorm damaged the insured roof."
    owned = await add_indexed_document(
        db_session, org_id=org_a, uploader_id=employee_id, name="owned.pdf", passage=passage
    )
    shared = await add_indexed_document(
        db_session, org_id=org_a, uploader_id=admin_id, name="shared.pdf", passage=passage
    )
    foreign = await add_indexed_document(
        db_session, org_id=org_b, uploader_id=multi_id, name="foreign.pdf", passage=passage
    )
    await add_indexed_document(
        db_session,
        org_id=org_a,
        uploader_id=employee_id,
        name="queued.pdf",
        passage=passage,
        status=DocumentStatus.QUEUED,
    )
    await add_indexed_document(
        db_session,
        org_id=org_a,
        uploader_id=employee_id,
        name="deleted.pdf",
        passage=passage,
        status=DocumentStatus.DELETED,
    )

    admin = await login_headers(client, "admin@acme.example.com", password)
    employee = await login_headers(client, "emp@acme.example.com", password)
    multi = await login_headers(client, "multi@both.example.com", password)
    super_admin = await login_headers(client, "super@platform.example.com", password)
    org_a_path = f"/api/v1/organizations/{org_a}"
    org_b_path = f"/api/v1/organizations/{org_b}"
    payload = {"query": "hailstorm", "mode": mode, "limit": 2}

    async def search(path: str, headers: dict[str, str]) -> list[dict]:
        response = await client.post(f"{path}/search", headers=headers, json=payload)
        assert response.status_code == 200, response.text
        return response.json()["items"]

    assert (await client.post(f"{org_a_path}/search", json=payload)).status_code == 401
    for principal in (employee, super_admin):
        foreign_search = await client.post(f"{org_b_path}/search", headers=principal, json=payload)
        assert foreign_search.status_code == 404
        assert foreign_search.json()["error"]["code"] == "ORG_NOT_FOUND"

    assert [hit["document_id"] for hit in await search(org_a_path, admin)] == [str(shared)]
    assert [hit["document_id"] for hit in await search(org_b_path, multi)] == [str(foreign)]
    assert await search(org_a_path, multi) == []
    assert await search(org_a_path, employee) == [
        {
            "document_id": str(owned),
            "filename": "owned.pdf",
            "chunk_position": 1,
            "source_position": 1,
            "page_number": 7,
            "source_start": 0,
            "source_end": len(passage),
            "passage": passage,
        }
    ]

    for member_id, headers, owned_ids in (
        (employee_id, employee, {str(owned)}),
        (multi_id, multi, set()),
    ):
        permission = f"{org_a_path}/documents/{shared}/permissions/{member_id}"
        assert (await client.put(permission, headers=admin)).status_code == 204
        granted = await search(org_a_path, headers)
        assert sorted(hit["document_id"] for hit in granted) == sorted(owned_ids | {str(shared)})
        assert (await client.delete(permission, headers=admin)).status_code == 204
        assert {hit["document_id"] for hit in await search(org_a_path, headers)} == owned_ids


async def test_search_combines_lexical_and_semantic_passages(client, db_session, seed_data) -> None:
    org_id = seed_data["org_a"].id
    user_id = seed_data["acme_employee"].id
    password = seed_data["password"]
    lexical = await add_indexed_document(
        db_session,
        org_id=org_id,
        uploader_id=user_id,
        name="glossary.pdf",
        passage="Glossary: hail means frozen rain, also called ice pellets.",
    )
    semantic = await add_indexed_document(
        db_session,
        org_id=org_id,
        uploader_id=user_id,
        name="roof-coverage.pdf",
        passage="The home insurance policy pays to replace rooftop tiles damaged by a storm.",
    )
    await add_indexed_document(
        db_session,
        org_id=org_id,
        uploader_id=user_id,
        name="flowers.pdf",
        passage="Plant daffodil bulbs in sandy soil during autumn.",
    )
    employee = await login_headers(client, "emp@acme.example.com", password)
    url = f"/api/v1/organizations/{org_id}/search"

    async def ids(**payload) -> list[str]:
        response = await client.post(url, headers=employee, json=payload)
        assert response.status_code == 200, response.text
        return [item["document_id"] for item in response.json()["items"]]

    assert await ids(mode="keyword", query="hail") == [str(lexical)]
    assert await ids(mode="keyword", query="unmatchedterm") == []
    query = "Can my insurance cover roof repairs after a storm?"
    assert await ids(mode="semantic", query=query, limit=1) == [str(semantic)]
    assert await ids(query=f"hail OR {query}", limit=2) == [str(lexical), str(semantic)]


async def test_search_validation_and_safe_embedding_failure(client, seed_data, monkeypatch) -> None:
    employee = await login_headers(client, "emp@acme.example.com", seed_data["password"])
    url = f"/api/v1/organizations/{seed_data['org_a'].id}/search"
    for payload in (
        {"query": " "},
        {"query": "a\x00b"},
        {"query": "x" * 1025},
        {"query": "roof", "limit": 51},
        {"query": "roof", "mode": "unknown"},
    ):
        response = await client.post(url, headers=employee, json=payload)
        assert response.status_code == 422, response.text

    def unavailable(_query: str) -> list[float]:
        raise IndexingError("PRIVATE_MODEL_PATH")

    monkeypatch.setattr(retrieval, "embed_search_query", unavailable)
    response = await client.post(url, headers=employee, json={"query": "roof", "mode": "keyword"})
    assert response.status_code == 200
    for mode in ("semantic", "hybrid"):
        response = await client.post(url, headers=employee, json={"query": "roof", "mode": mode})
        assert response.status_code == 503, response.text
        assert response.json()["error"]["code"] == "SEARCH_EMBEDDING_UNAVAILABLE"
        assert "PRIVATE_MODEL_PATH" not in response.text

    monkeypatch.undo()
    query = "roof " * 100 + "ice " * 55 + "a " * 105
    response = await client.post(url, headers=employee, json={"query": query, "mode": "semantic"})
    assert response.status_code == 422, response.text
