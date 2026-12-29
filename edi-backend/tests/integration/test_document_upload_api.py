from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
import pytest
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import Document, Organization, User
from app.modules.documents.models.validation import DOCX, PDF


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
    assert doc.access_policy == "private" and doc.status == "uploaded"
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
