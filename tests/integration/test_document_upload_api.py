from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
import pytest
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import AuditEvent, Document, DocumentPermission, Organization, User
from app.modules.documents.models.document import DocumentStatus
from app.modules.documents.models.validation import DOCX, PDF
from app.modules.documents.storage import LocalOriginalFileStorage
from app.worker.celery_app import celery_app


@pytest.fixture(autouse=True)
def mock_document_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(celery_app, "send_task", Mock())


def _pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _docx(document_xml: str | None = None) -> bytes:
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" ContentType='
            '"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        archive.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="word/document.xml" Type='
            '"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"/>'
            "</Relationships>",
        )
        archive.writestr(
            "word/document.xml",
            document_xml if document_xml is not None else (
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>Example</w:t></w:r></w:p></w:body></w:document>"
            ),
        )
    return buffer.getvalue()


async def _login(client: httpx.AsyncClient, email: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": "StrongPass123!"}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _org_id(value: object) -> uuid.UUID:
    assert isinstance(value, Organization)
    return value.id


@pytest.mark.parametrize(
    ("filename", "content_type", "content"),
    [("Sample.PDF", PDF, _pdf()), ("Policy.docx", DOCX, _docx())],
)
async def test_upload_stores_original_and_private_metadata(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
    filename: str,
    content_type: str,
    content: bytes,
) -> None:
    org_id = _org_id(seed_data["org_a"])
    uploader = seed_data["acme_employee"]
    assert isinstance(uploader, User)
    uploader_id = uploader.id
    test_settings.local_storage_path = str(tmp_path)
    headers = await _login(client, "emp@acme.example.com")

    response = await client.post(
        f"/api/v1/organizations/{org_id}/documents",
        params={"filename": filename},
        headers={**headers, "Content-Type": content_type},
        content=content,
    )
    assert response.status_code == 201, response.text
    document_id = uuid.UUID(response.json()["id"])
    assert response.json() == {"id": str(document_id), "status": "uploaded"}
    doc = await db_session.get(Document, document_id)
    assert doc is not None
    assert doc.organization_id == org_id and doc.uploader_id == uploader_id
    assert doc.original_filename == filename and doc.content_type == content_type
    assert doc.size_bytes == len(content) and doc.created_at is not None
    assert doc.access_policy == "private" and doc.status == "queued"
    assert doc.storage_key != doc.id
    original, = tmp_path.iterdir()
    assert original.name == doc.storage_key.hex and original.read_bytes() == content


async def test_invalid_cross_tenant_and_oversized_uploads_leave_no_files_or_rows(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
) -> None:
    org_a = _org_id(seed_data["org_a"])
    org_b = _org_id(seed_data["org_b"])
    path = f"/api/v1/organizations/{org_a}/documents"
    test_settings.local_storage_path = str(tmp_path)
    assert test_settings.max_upload_size_mb == 25
    headers = await _login(client, "admin@acme.example.com")
    assert (
        await client.post(path, params={"filename": "policy.pdf"}, content=b"")
    ).status_code == 401
    wrong_tenant = await client.post(
        f"/api/v1/organizations/{org_b}/documents",
        params={"filename": "policy.pdf"},
        headers={**headers, "Content-Type": PDF},
        content=_pdf(),
    )
    assert wrong_tenant.status_code == 404
    super_admin = await _login(client, "super@platform.example.com")
    outside_membership = await client.post(
        path, params={"filename": "policy.pdf"},
        headers={**super_admin, "Content-Type": PDF}, content=_pdf(),
    )
    assert outside_membership.status_code == 404

    unsafe_xml = '<!DOCTYPE document [<!ENTITY value "sample">]><document>&value;</document>'
    for filename, content_type, content, expected in [
        ("../unsafe.pdf", PDF, _pdf(), 422),
        ("unsafe\\name.pdf", PDF, _pdf(), 422),
        ("policy.exe", PDF, _pdf(), 415),
        ("policy.pdf", DOCX, _pdf(), 415),
        ("policy.pdf", PDF, b"", 422),
        ("policy.pdf", PDF, b"%PDF-1.7\ninvalid\n%%EOF", 422),
        ("policy.docx", DOCX, b"PK\x03\x04invalid", 422),
        ("policy.docx", DOCX, _docx(unsafe_xml), 422),
    ]:
        response = await client.post(
            path,
            params={"filename": filename},
            headers={**headers, "Content-Type": content_type},
            content=content,
        )
        assert response.status_code == expected, response.text

    async def oversized_chunks() -> AsyncIterator[bytes]:
        chunk = b"x" * (1024 * 1024)
        for _ in range(25):
            yield chunk
        yield b"x"

    oversized = await client.post(
        path, params={"filename": "policy.pdf"},
        headers={**headers, "Content-Type": PDF}, content=oversized_chunks(),
    )
    assert oversized.status_code == 413, oversized.text
    assert not list(tmp_path.iterdir())
    assert (await db_session.scalars(select(Document))).all() == []


async def test_dependency_failures_do_not_leave_an_upload(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org_id = _org_id(seed_data["org_a"])
    path = f"/api/v1/organizations/{org_id}/documents"
    headers = {**await _login(client, "admin@acme.example.com"), "Content-Type": PDF}

    unavailable_path = tmp_path / "not-a-directory"
    unavailable_path.write_text("test")
    test_settings.local_storage_path = str(unavailable_path)
    response = await client.post(
        path, params={"filename": "policy.pdf"}, headers=headers, content=_pdf()
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DOCUMENT_STORAGE_UNAVAILABLE"

    originals = tmp_path / "originals"
    test_settings.local_storage_path = str(originals)
    failure = OperationalError(None, None, OSError("database connection lost"))
    monkeypatch.setattr(db_session, "commit", AsyncMock(side_effect=failure))
    response = await client.post(
        path, params={"filename": "policy.pdf"}, headers=headers, content=_pdf()
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DOCUMENT_METADATA_UNAVAILABLE"
    assert not list(originals.iterdir())
    assert (await db_session.scalars(select(Document))).all() == []


async def _library_upload(
    client: httpx.AsyncClient, path: str, headers: dict[str, str], content: bytes
) -> str:
    response = await client.post(
        path, params={"filename": "Plan été.pdf"},
        headers={**headers, "Content-Type": PDF}, content=content,
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def test_library_metadata_and_download_are_scoped_to_document_permissions(
    client: httpx.AsyncClient,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
) -> None:
    org_a = _org_id(seed_data["org_a"])
    org_b = _org_id(seed_data["org_b"])
    path = f"/api/v1/organizations/{org_a}/documents"
    other_path = f"/api/v1/organizations/{org_b}/documents"
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    peer = await _login(client, "multi@both.example.com")
    admin = await _login(client, "admin@acme.example.com")
    other_admin = await _login(client, "admin@beacon.example.com")
    platform_admin = await _login(client, "super@platform.example.com")
    content = _pdf()
    document_id = await _library_upload(client, path, owner, content)
    peer_document_id = await _library_upload(client, path, peer, content)
    detail_path = f"{path}/{document_id}"

    assert (await client.get(path)).status_code == 401
    listing = await client.get(path, headers=owner)
    assert listing.status_code == 200
    assert listing.headers["Cache-Control"] == "private, no-store"
    assert listing.json()["total"] == 1
    item, = listing.json()["items"]
    assert item["id"] == document_id
    assert item["status"] == "queued"
    assert item["original_filename"] == "Plan été.pdf"
    assert item["size_bytes"] == len(content)
    assert "storage_key" not in item

    page = await client.get(path, headers=admin, params={"limit": 1, "offset": 1})
    assert page.json()["total"] == 2
    assert page.json()["items"] == [item]
    first_page = await client.get(path, headers=admin, params={"limit": 1})
    assert first_page.json()["items"][0]["id"] == peer_document_id
    assert (await client.get(detail_path, headers=admin)).json() == item
    assert (await client.get(detail_path, headers=peer)).status_code == 404
    assert (await client.get(detail_path, headers=other_admin)).status_code == 404
    assert (await client.get(path, headers=platform_admin)).status_code == 404
    assert (
        await client.get(f"{other_path}/{document_id}", headers=other_admin)
    ).status_code == 404
    assert (await client.delete(detail_path, headers=peer)).status_code == 404
    assert (
        await client.delete(f"{other_path}/{document_id}", headers=other_admin)
    ).status_code == 404

    download_path = f"{detail_path}/download"
    assert (await client.get(download_path, headers=admin)).status_code == 404
    assert (await client.get(download_path, headers=peer)).status_code == 404
    assert (
        await client.get(f"{other_path}/{document_id}/download", headers=other_admin)
    ).status_code == 404
    download = await client.get(download_path, headers=owner)
    assert download.status_code == 200
    assert download.content == content
    assert download.headers["Content-Length"] == str(len(content))
    assert download.headers["Content-Type"] == PDF
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    assert download.headers["Content-Disposition"] == (
        "attachment; filename*=UTF-8''Plan%20%C3%A9t%C3%A9.pdf"
    )


async def test_status_filters_and_admin_deletion_leave_only_the_lifecycle_record(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
) -> None:
    org_id = _org_id(seed_data["org_a"])
    path = f"/api/v1/organizations/{org_id}/documents"
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    admin = await _login(client, "admin@acme.example.com")
    document_id = await _library_upload(client, path, owner, _pdf())
    detail_path = f"{path}/{document_id}"
    document = await db_session.get(Document, uuid.UUID(document_id))
    assert document is not None and document.storage_key is not None
    original = tmp_path / document.storage_key.hex

    for state in (
        DocumentStatus.QUEUED, DocumentStatus.PROCESSING,
        DocumentStatus.INDEXED, DocumentStatus.FAILED,
    ):
        document.status = state
        await db_session.commit()
        detail = await client.get(detail_path, headers=owner)
        assert detail.json()["status"] == state
        matching = await client.get(path, headers=owner, params={"status": state})
        assert matching.json()["items"] == [detail.json()]
    assert (await client.get(path, headers=owner, params={"status": "other"})).status_code == 422

    assert (await client.delete(detail_path, headers=admin)).status_code == 204
    assert not original.exists()
    assert (await client.delete(detail_path, headers=owner)).status_code == 204
    assert (await client.get(f"{detail_path}/download", headers=owner)).status_code == 404

    detail = await client.get(detail_path, headers=owner)
    tombstone = detail.json()
    assert tombstone["status"] == "deleted"
    assert set(tombstone) == {
        "id", "organization_id", "uploader_id", "status", "created_at", "deleted_at",
    }
    assert (await client.get(path, headers=owner)).json()["items"] == []
    deleted = await client.get(path, headers=admin, params={"status": "deleted"})
    assert deleted.json()["items"] == [tombstone]
    await db_session.refresh(document)
    assert document.storage_key is None
    events = await db_session.scalars(
        select(AuditEvent).where(
            AuditEvent.event_type == "document.deleted", AuditEvent.target_id == document_id
        )
    )
    assert len(events.all()) == 1


async def test_file_cleanup_can_retry_after_access_is_revoked(
    client: httpx.AsyncClient,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org_id = _org_id(seed_data["org_a"])
    path = f"/api/v1/organizations/{org_id}/documents"
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    document_id = await _library_upload(client, path, owner, _pdf())
    detail_path = f"{path}/{document_id}"
    original, = tmp_path.iterdir()

    with monkeypatch.context() as failure:
        failure.setattr(LocalOriginalFileStorage, "remove", AsyncMock(side_effect=PermissionError))
        blocked = await client.delete(detail_path, headers=owner)
        assert blocked.status_code == 503
        assert blocked.json()["error"]["code"] == "DOCUMENT_STORAGE_UNAVAILABLE"

    assert original.exists()
    assert (await client.get(f"{detail_path}/download", headers=owner)).status_code == 404
    assert (await client.get(detail_path, headers=owner)).json()["status"] == "deleted"
    assert (await client.delete(detail_path, headers=owner)).status_code == 204
    assert not original.exists()


async def test_read_grant_is_audited_and_revocation_takes_effect_with_the_same_token(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
) -> None:
    org_id = _org_id(seed_data["org_a"])
    recipient = seed_data["multi_user"]
    owner_user = seed_data["acme_employee"]
    assert isinstance(recipient, User) and isinstance(owner_user, User)
    recipient_id, owner_id = recipient.id, owner_user.id
    path = f"/api/v1/organizations/{org_id}/documents"
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    reader = await _login(client, "multi@both.example.com")
    admin = await _login(client, "admin@acme.example.com")
    content = _pdf()
    document_id = await _library_upload(client, path, owner, content)
    detail_path = f"{path}/{document_id}"
    permissions = f"{detail_path}/permissions"
    grant_path = f"{permissions}/{recipient_id}"

    assert (await client.get(detail_path, headers=reader)).status_code == 404
    assert (await client.get(f"{detail_path}/download", headers=reader)).status_code == 404
    assert (await client.get(path, headers=reader)).json()["items"] == []
    assert (await client.put(f"{permissions}/{owner_id}", headers=admin)).status_code == 409

    assert (await client.put(grant_path, headers=admin)).status_code == 204
    assert (await client.put(grant_path, headers=admin)).status_code == 204
    listed = await client.get(permissions, headers=admin, params={"limit": 1})
    assert listed.json() == {"user_ids": [str(recipient_id)], "total": 1, "limit": 1, "offset": 0}
    assert listed.headers["Cache-Control"] == "private, no-store"
    document = await client.get(detail_path, headers=reader)
    assert document.status_code == 200
    assert (await client.get(path, headers=reader)).json()["items"] == [document.json()]
    download = await client.get(f"{detail_path}/download", headers=reader)
    assert download.status_code == 200 and download.content == content
    assert (await client.delete(detail_path, headers=reader)).status_code == 404
    assert (await client.get(permissions, headers=reader)).status_code == 403

    assert (await client.delete(grant_path, headers=admin)).status_code == 204
    assert (await client.delete(grant_path, headers=admin)).status_code == 204
    assert (await client.get(permissions, headers=admin)).json()["total"] == 0
    assert (await client.get(path, headers=reader)).json()["total"] == 0
    assert (await client.get(detail_path, headers=reader)).status_code == 404
    assert (await client.get(f"{detail_path}/download", headers=reader)).status_code == 404
    assert (await client.get(f"{detail_path}/download", headers=owner)).status_code == 200

    events = (await db_session.scalars(
        select(AuditEvent).where(AuditEvent.target_type == "document",
                                 AuditEvent.target_id == document_id)
    )).all()
    assert len(events) == 2
    assert {event.event_type for event in events} == {
        "document.access_granted", "document.access_revoked",
    }
    assert all(event.event_metadata == {"grantee_user_id": str(recipient_id)} for event in events)

    assert (await client.put(grant_path, headers=admin)).status_code == 204
    assert (await client.delete(detail_path, headers=owner)).status_code == 204
    grant = await db_session.get(DocumentPermission, (org_id, uuid.UUID(document_id), recipient_id))
    assert grant is None
    assert (await client.get(detail_path, headers=reader)).status_code == 404


async def test_permission_endpoints_and_database_reject_cross_tenant_grants(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
) -> None:
    org_a = _org_id(seed_data["org_a"])
    org_b = _org_id(seed_data["org_b"])
    foreign_user = seed_data["beacon_admin"]
    inactive_user = seed_data["inactive_user"]
    multi_user = seed_data["multi_user"]
    assert isinstance(foreign_user, User) and isinstance(inactive_user, User)
    assert isinstance(multi_user, User)
    foreign_id, inactive_id, multi_id = foreign_user.id, inactive_user.id, multi_user.id
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    admin = await _login(client, "admin@acme.example.com")
    foreign_admin = await _login(client, "admin@beacon.example.com")
    member_both = await _login(client, "multi@both.example.com")
    platform = await _login(client, "super@platform.example.com")
    path_a = f"/api/v1/organizations/{org_a}/documents"
    document_id = await _library_upload(client, path_a, owner, _pdf())
    detail_a = f"{path_a}/{document_id}"
    detail_b = f"/api/v1/organizations/{org_b}/documents/{document_id}"
    grant_path = f"{detail_a}/permissions/{multi_id}"

    assert (await client.put(grant_path)).status_code == 401
    assert (await client.put(grant_path, headers=owner)).status_code == 403
    assert (await client.put(grant_path, headers=platform)).status_code == 404
    assert (await client.put(grant_path, headers=foreign_admin)).status_code == 404
    assert (
        await client.put(f"{detail_b}/permissions/{foreign_id}", headers=foreign_admin)
    ).status_code == 404
    assert (
        await client.put(f"{detail_a}/permissions/{foreign_id}", headers=admin)
    ).status_code == 404
    assert (
        await client.put(f"{detail_a}/permissions/{inactive_id}", headers=admin)
    ).status_code == 404
    assert (await client.get(detail_b, headers=foreign_admin)).status_code == 404
    assert (await client.get(f"{detail_b}/download", headers=foreign_admin)).status_code == 404

    for organization_id in (org_a, org_b):
        with pytest.raises(IntegrityError):
            async with db_session.begin_nested():
                db_session.add(DocumentPermission(
                    organization_id=organization_id,
                    document_id=uuid.UUID(document_id),
                    user_id=foreign_id,
                ))
                await db_session.flush()

    assert (await client.put(grant_path, headers=admin)).status_code == 204
    assert (await client.delete(grant_path, headers=foreign_admin)).status_code == 404
    assert (
        await client.delete(f"{detail_b}/permissions/{multi_id}", headers=foreign_admin)
    ).status_code == 404
    assert (await client.get(detail_a, headers=member_both)).status_code == 200
    assert (await client.get(detail_b, headers=member_both)).status_code == 404
    assert (await client.get(f"{detail_b}/download", headers=member_both)).status_code == 404

    deactivated = await client.post(
        f"/api/v1/organizations/{org_a}/users/{multi_id}/deactivate", headers=admin
    )
    assert deactivated.status_code == 200
    active_elsewhere = await _login(client, "multi@both.example.com")
    assert (await client.get(detail_a, headers=active_elsewhere)).status_code == 404
    assert (await client.get(f"{detail_a}/download", headers=active_elsewhere)).status_code == 404
    assert (await client.put(grant_path, headers=admin)).status_code == 404
    assert (await client.delete(grant_path, headers=admin)).status_code == 204
