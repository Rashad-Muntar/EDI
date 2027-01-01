from __future__ import annotations

import json
import re
import subprocess
import uuid
from contextlib import asynccontextmanager
from io import BytesIO
from itertools import pairwise
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from kombu.exceptions import OperationalError
from pydantic import HttpUrl, SecretStr
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.db.base import utcnow
from app.db.models import AuditEvent, Document, DocumentChunk, ExtractedPage, ProcessingJob
from app.modules.documents.models.validation import DOCX, PDF
from app.modules.documents.storage import LocalOriginalFileStorage, SupabaseOriginalFileStorage
from app.modules.ingestion import ocr
from app.modules.ingestion.extraction import ExtractionError, PageText
from app.modules.ingestion.indexing import INDEX_PROFILE, IndexingError, build_index
from app.modules.ingestion.models import JobStatus
from app.modules.ingestion.service import DISPATCH_GRACE, WORKER_LEASE, Delivery, process_delivery
from app.worker import celery_app as worker
from app.worker.celery_app import INGESTION_TASK, celery_app
from tests.integration.test_document_upload_api import _docx, _login, _org_id, _pdf


class TestEmbeddingProvider:
    profile = INDEX_PROFILE

    def token_offsets(self, text: str) -> list[tuple[int, int]]:
        return [match.span() for match in re.finditer(r"\S+", text)]

    def encode_batch(self, texts: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (INDEX_PROFILE[2] - 1) for _ in texts]


@pytest.fixture(autouse=True)
def embedding_provider(monkeypatch: pytest.MonkeyPatch) -> TestEmbeddingProvider:
    provider = TestEmbeddingProvider()
    monkeypatch.setattr("app.modules.ingestion.service.get_embedding_provider", lambda: provider)
    return provider


@pytest.fixture
def publisher(monkeypatch: pytest.MonkeyPatch) -> Mock:
    send = Mock()
    monkeypatch.setattr(celery_app, "send_task", send)
    return send


def _text_pdf() -> bytes:
    writer = PdfWriter()
    for text in (b"First digital page", b"Second digital page"):
        page = writer.add_blank_page(100, 100)
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {
                        NameObject("/F1"): DictionaryObject(
                            {
                                NameObject("/Type"): NameObject("/Font"),
                                NameObject("/Subtype"): NameObject("/Type1"),
                                NameObject("/BaseFont"): NameObject("/Helvetica"),
                            }
                        ),
                    }
                ),
            }
        )
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 8 60 Td (" + text + b") Tj ET")
        page.replace_contents(stream)
    result = BytesIO()
    writer.write(result)
    return result.getvalue()


async def _upload(
    client: httpx.AsyncClient,
    org_id: uuid.UUID,
    owner: dict[str, str],
    mime_type: str,
    content: bytes,
) -> uuid.UUID:
    filename = "original.pdf" if mime_type == PDF else "original.docx"
    response = await client.post(
        f"/api/v1/organizations/{org_id}/documents",
        params={"filename": filename},
        headers={**owner, "Content-Type": mime_type},
        content=content,
    )
    assert response.status_code == 201, response.text
    document_id = uuid.UUID(response.json()["id"])
    assert response.json() == {"id": str(document_id), "status": "uploaded"}
    return document_id


async def test_shared_storage_upload_worker_and_download(
    client, db_session, seed_data, test_settings, publisher, monkeypatch
):
    test_settings.storage_backend = "supabase"
    test_settings.supabase_url = HttpUrl("https://portfolio.supabase.co")
    test_settings.supabase_storage_bucket = "originals"
    test_settings.supabase_secret_key = SecretStr("sb_secret_fixture")
    monkeypatch.setattr("app.modules.ingestion.service.get_settings", lambda: test_settings)
    objects = {}

    def respond(request):
        key = request.url.path.rsplit("/", 1)[-1]
        assert request.headers["apikey"] == "sb_secret_fixture"
        if request.method == "POST":
            objects[key] = request.content
            return httpx.Response(200, json={})
        assert request.url.path.startswith("/storage/v1/object/authenticated/originals/")
        return httpx.Response(200, content=objects[key])

    transport = httpx.MockTransport(respond)
    monkeypatch.setattr(
        SupabaseOriginalFileStorage, "_client",
        lambda adapter: httpx.AsyncClient(transport=transport, headers=adapter.headers),
    )
    org_id = _org_id(seed_data["org_a"])
    owner = await _login(client, "emp@acme.example.com")
    original = _text_pdf()
    document_id = await _upload(client, org_id, owner, PDF, original)
    await process_delivery(db_session, _delivery(publisher))
    document = await db_session.get(Document, document_id)
    assert document is not None and document.status == "indexed"
    chunks = (
        await db_session.scalars(select(DocumentChunk).order_by(DocumentChunk.position))
    ).all()
    assert [chunk.text for chunk in chunks] == ["First digital page", "Second digital page"]
    downloaded = await client.get(
        f"/api/v1/organizations/{org_id}/documents/{document_id}/download", headers=owner
    )
    assert downloaded.status_code == 200 and downloaded.content == original


def _delivery(publisher: Mock) -> Delivery:
    assert publisher.call_args.args == (INGESTION_TASK,)
    organization, job, generation, attempts = publisher.call_args.kwargs["args"]
    return Delivery(uuid.UUID(organization), uuid.UUID(job), generation, attempts)


@pytest.mark.parametrize("failure", [False, True])
async def test_ingestion_worker_preserves_job_correlation_and_safe_timing(
    client,
    db_session,
    seed_data,
    test_settings,
    tmp_path,
    publisher,
    monkeypatch,
    json_logging,
    failure,
):
    org_id = _org_id(seed_data["org_a"])
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    cid = str(uuid.uuid4())
    private_name = "PRIVATE_FILENAME_MARKER.docx"
    document = _docx(
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>PRIVATE_CONTENT_MARKER</w:t></w:r></w:p></w:body></w:document>"
    )
    upload = await client.post(
        f"/api/v1/organizations/{org_id}/documents",
        params={"filename": private_name},
        headers={**owner, "Content-Type": DOCX, "X-Correlation-ID": cid},
        content=document,
    )
    assert upload.status_code == 201
    args = publisher.call_args.kwargs["args"]
    headers = publisher.call_args.kwargs["headers"]
    assert headers == {"edi_correlation_id": cid}

    @asynccontextmanager
    async def worker_session():
        yield db_session

    monkeypatch.setattr(worker, "get_session_factory", lambda: worker_session)
    monkeypatch.setattr(worker, "get_settings", lambda: test_settings)
    if failure:

        def fail(*_):
            raise ExtractionError("INVALID_ORIGINAL") from RuntimeError("PRIVATE_FAILURE_MARKER")

        monkeypatch.setattr("app.modules.ingestion.service.extract_text", fail)

    await run_in_threadpool(
        celery_app.tasks[INGESTION_TASK].apply, args=args, headers=headers, throw=True
    )
    text = json_logging.getvalue()
    for secret in (
        private_name,
        "PRIVATE_CONTENT_MARKER",
        "PRIVATE_FAILURE_MARKER",
        owner["Authorization"],
    ):
        assert secret not in text
    logs = {
        row["event"]: row
        for row in map(json.loads, text.splitlines())
        if row.get("job_id") == args[1]
    }
    for event in (
        "ingestion_dispatched",
        "ingestion_processing_started",
        "ingestion_processing_finished",
    ):
        assert logs[event]["correlation_id"] == cid and logs[event]["generation"] == 1
    finished = logs["ingestion_processing_finished"]
    assert finished["attempt"] == 1 and finished["duration_ms"] >= 0
    assert finished["outcome"] == ("failed" if failure else "succeeded")
    assert finished["failure_code"] == ("INVALID_ORIGINAL" if failure else None)


@pytest.mark.parametrize(
    ("mime_type", "source", "expected"),
    [
        (PDF, _text_pdf(), [(1, "First digital page"), (2, "Second digital page")]),
        (DOCX, _docx(), [(None, "Example")]),
    ],
)
async def test_upload_queues_digital_extraction_and_replay_is_idempotent(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
    publisher: Mock,
    monkeypatch: pytest.MonkeyPatch,
    mime_type: str,
    source: bytes,
    expected: list[tuple[int | None, str]],
) -> None:
    org_id = _org_id(seed_data["org_a"])
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    admin = await _login(client, "admin@acme.example.com")
    document_id = await _upload(client, org_id, owner, mime_type, source)
    assert publisher.call_count == 1
    delivery = _delivery(publisher)
    assert delivery.organization_id == org_id
    jobs_path = f"/api/v1/organizations/{org_id}/ingestion/jobs"
    path = f"{jobs_path}/{delivery.job_id}"
    queued = await client.get(jobs_path, headers=admin, params={"status": "queued"})
    assert queued.json()["total"] == 1
    assert queued.json()["items"][0]["document_id"] == str(document_id)
    assert (await client.get(path, headers=admin)).json()["status"] == "queued"

    original_open = LocalOriginalFileStorage.open

    async def observe_processing(storage: LocalOriginalFileStorage, key: uuid.UUID):
        progress = (await client.get(path, headers=admin)).json()
        assert progress["status"] == "processing" and progress["attempts"] == 1
        return await original_open(storage, key)

    monkeypatch.setattr(LocalOriginalFileStorage, "open", observe_processing)
    await process_delivery(db_session, delivery, storage_path=tmp_path)
    await process_delivery(db_session, delivery, storage_path=tmp_path)
    completed = (await client.get(path, headers=admin)).json()
    assert completed["status"] == "succeeded" and completed["attempts"] == 1
    assert "text" not in completed
    pages = (await db_session.scalars(select(ExtractedPage).order_by(ExtractedPage.position))).all()
    assert [(page.page_number, page.text) for page in pages] == expected
    assert all(page.document_id == document_id and page.organization_id == org_id for page in pages)
    document = await db_session.get(Document, document_id)
    assert document is not None and document.status == "indexed"
    chunks = (
        await db_session.scalars(select(DocumentChunk).order_by(DocumentChunk.position))
    ).all()
    assert [chunk.text for chunk in chunks] == [page.text for page in pages]
    for chunk in chunks:
        source_page = pages[chunk.source_position - 1]
        assert chunk.organization_id == org_id and chunk.document_id == document_id
        assert chunk.text == source_page.text[chunk.source_start : chunk.source_end]
        profile = chunk.embedding_model, chunk.embedding_revision, chunk.embedding_dimensions
        assert profile == INDEX_PROFILE
        assert len(chunk.embedding) == INDEX_PROFILE[2]
    await client.delete(f"/api/v1/organizations/{org_id}/documents/{document_id}", headers=owner)
    assert (await db_session.scalars(select(ExtractedPage))).all() == []
    assert (await db_session.scalars(select(DocumentChunk))).all() == []
    assert (await client.get(path, headers=admin)).status_code == 404


async def test_worker_failure_has_bounded_retries_and_admin_retry_fences_old_messages(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
    publisher: Mock,
) -> None:
    org_a = _org_id(seed_data["org_a"])
    org_b = _org_id(seed_data["org_b"])
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    admin = await _login(client, "admin@acme.example.com")
    outsider = await _login(client, "admin@beacon.example.com")
    await _upload(client, org_a, owner, PDF, _text_pdf())
    original_delivery = _delivery(publisher)
    path = f"/api/v1/organizations/{org_a}/ingestion/jobs/{original_delivery.job_id}"
    other_path = f"/api/v1/organizations/{org_b}/ingestion/jobs/{original_delivery.job_id}"
    for attempt in range(3):
        delivery = _delivery(publisher)
        assert delivery.attempts == attempt
        await process_delivery(db_session, delivery, storage_path=tmp_path / "unavailable")
    assert [call.kwargs["countdown"] for call in publisher.call_args_list] == [0, 2, 4]
    result = (await client.get(path, headers=admin)).json()
    assert result["status"] == "failed" and result["attempts"] == 3
    assert result["failure_code"] == "ORIGINAL_UNAVAILABLE" and result["can_retry"]
    assert str(tmp_path) not in result["failure_message"]
    assert len(list(tmp_path.iterdir())) == 1
    assert (await client.get(path, headers=owner)).status_code == 403
    assert (await client.post(f"{path}/retry", headers=owner)).status_code == 403
    assert (await client.get(path, headers=outsider)).status_code == 404
    assert (await client.post(f"{other_path}/retry", headers=outsider)).status_code == 404
    assert (await client.post(f"{path}/retry", headers=admin)).status_code == 202
    retried = _delivery(publisher)
    assert retried.generation == original_delivery.generation + 1 and retried.attempts == 0
    await process_delivery(db_session, original_delivery, storage_path=tmp_path)
    assert (await client.get(path, headers=admin)).json()["status"] == "queued"
    await process_delivery(db_session, retried, storage_path=tmp_path)
    assert (await client.get(path, headers=admin)).json()["status"] == "succeeded"
    audit = await db_session.scalar(
        select(AuditEvent).where(AuditEvent.event_type == "document.extraction_retried")
    )
    assert audit is not None and audit.target_id == str(retried.job_id)


async def test_broker_failure_and_textless_document_have_safe_distinct_outcomes(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
    publisher: Mock,
) -> None:
    org_id = _org_id(seed_data["org_a"])
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    admin = await _login(client, "admin@acme.example.com")
    publisher.side_effect = OperationalError("private broker address and credentials")
    await _upload(client, org_id, owner, PDF, _pdf())
    queued = _delivery(publisher)
    path = f"/api/v1/organizations/{org_id}/ingestion/jobs/{queued.job_id}"
    unavailable = (await client.get(path, headers=admin)).json()
    assert unavailable["status"] == "failed" and unavailable["can_retry"]
    assert unavailable["failure_code"] == "QUEUE_UNAVAILABLE"
    assert "credentials" not in unavailable["failure_message"]
    assert (await client.post(f"{path}/retry", headers=admin)).status_code == 503

    publisher.side_effect = None
    assert (await client.post(f"{path}/retry", headers=admin)).status_code == 202
    await process_delivery(db_session, _delivery(publisher), storage_path=tmp_path)
    failed = (await client.get(path, headers=admin)).json()
    assert failed["failure_code"] == "NO_EXTRACTABLE_TEXT" and not failed["can_retry"]
    assert failed["attempts"] == 1 and failed["status"] == "failed"
    assert (await client.post(f"{path}/retry", headers=admin)).status_code == 409
    assert len(list(tmp_path.iterdir())) == 1


async def test_existing_upload_and_stalled_dispatch_can_be_recovered(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
    publisher: Mock,
) -> None:
    org_id = _org_id(seed_data["org_a"])
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    admin = await _login(client, "admin@acme.example.com")
    document_id = await _upload(client, org_id, owner, DOCX, _docx())
    job = await db_session.get(ProcessingJob, _delivery(publisher).job_id)
    doc = await db_session.get(Document, document_id)
    assert job is not None and doc is not None
    await db_session.delete(job)
    doc.status = "uploaded"
    await db_session.commit()

    jobs_path = f"/api/v1/organizations/{org_id}/ingestion/jobs"
    request = {"document_id": str(document_id)}
    assert (await client.post(jobs_path, headers=owner, json=request)).status_code == 403
    response = await client.post(jobs_path, headers=admin, json=request)
    assert response.status_code == 202
    job_id = uuid.UUID(response.json()["id"])
    assert (await client.post(jobs_path, headers=admin, json=request)).json() == response.json()
    assert publisher.call_count == 2

    interrupted = await db_session.get(ProcessingJob, job_id)
    assert interrupted is not None
    interrupted.status = JobStatus.QUEUED
    interrupted.dispatched_at = None
    interrupted.updated_at = utcnow() - 2 * DISPATCH_GRACE
    await db_session.commit()
    failure = await client.get(jobs_path, headers=admin, params={"status": "failed"})
    assert failure.json()["items"][0]["failure_code"] == "QUEUE_UNCONFIRMED"
    assert (await client.post(f"{jobs_path}/{job_id}/retry", headers=admin)).status_code == 202

    delivery = _delivery(publisher)
    claimed = await db_session.get(ProcessingJob, job_id, populate_existing=True)
    assert claimed is not None
    claimed.status = JobStatus.PROCESSING
    claimed.attempts = 1
    await db_session.commit()
    wait = await process_delivery(db_session, delivery, storage_path=tmp_path)
    assert wait is not None and wait > 0

    claimed = await db_session.get(ProcessingJob, job_id, populate_existing=True)
    assert claimed is not None
    claimed.updated_at = utcnow() - 2 * WORKER_LEASE
    await db_session.commit()
    await process_delivery(db_session, delivery, storage_path=tmp_path)
    recovered = _delivery(publisher)
    assert recovered.generation == delivery.generation and recovered.attempts == 1
    await process_delivery(db_session, recovered, storage_path=tmp_path)
    result = (await client.get(f"{jobs_path}/{job_id}", headers=admin)).json()
    assert result["status"] == "succeeded" and result["attempts"] == 2


def _add_image_page(writer: PdfWriter, *, sparse_text: bool = False) -> None:
    if sparse_text:
        page = writer.add_page(PdfReader(BytesIO(_text_pdf())).pages[0])
    else:
        page = writer.add_blank_page(100, 100)
    resources = page.get("/Resources", DictionaryObject()).get_object()
    picture = DecodedStreamObject()
    picture.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(2),
            NameObject("/Height"): NumberObject(2),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
        }
    )
    picture.set_data(b"\x00\xff\xff\x00")
    resources[NameObject("/XObject")] = DictionaryObject(
        {
            NameObject("/Scan"): writer._add_object(picture),
        }
    )
    page[NameObject("/Resources")] = resources
    stream = DecodedStreamObject()
    draw = b"q 72 0 0 72 0 0 cm /Scan Do Q"
    native = page.get_contents() if sparse_text else None
    stream.set_data((native.get_data() + b"\n" if native is not None else b"") + draw)
    page.replace_contents(stream)


def _scan_pdf(mixed: bool) -> bytes:
    writer = PdfWriter()
    _add_image_page(writer)
    if mixed:
        writer.add_page(PdfReader(BytesIO(_text_pdf())).pages[1])
        writer.add_blank_page(100, 100)
    _add_image_page(writer, sparse_text=mixed)
    result = BytesIO()
    writer.write(result)
    return result.getvalue()


@pytest.mark.parametrize("mixed", [False, True])
async def test_worker_recognizes_scan_pages_and_retains_pdf_page_numbers(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
    publisher: Mock,
    monkeypatch: pytest.MonkeyPatch,
    mixed: bool,
) -> None:
    org_id = _org_id(seed_data["org_a"])
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    admin = await _login(client, "admin@acme.example.com")
    original = _scan_pdf(mixed)
    rendered = []
    scratch = []

    def run_tool(command, *, cwd, **options):
        scratch.append(cwd)
        assert options["check"] and options["timeout"] > 0
        assert options["stderr"] == subprocess.DEVNULL
        if command[0] == "pdftoppm":
            number = int(command[command.index("-f") + 1])
            assert command[command.index("-l") + 1] == str(number)
            assert (cwd / "original.pdf").read_bytes() == original
            assert not list(cwd.glob("*.pgm"))
            rendered.append(number)
            (cwd / f"{command[-1]}.pgm").write_bytes(b"image")
        else:
            assert command[-2:] == ["-l", "eng"]
            assert options["env"]["OMP_THREAD_LIMIT"] == "1"
            assert (cwd / command[1]).is_file()
            (cwd / f"{command[2]}.txt").write_text(
                f"Recognized words from scanned page {rendered[-1]}", encoding="utf-8"
            )

    monkeypatch.setattr(ocr.subprocess, "run", run_tool)
    document_id = await _upload(client, org_id, owner, PDF, original)
    delivery = _delivery(publisher)
    job_path = f"/api/v1/organizations/{org_id}/ingestion/jobs/{delivery.job_id}"
    if not mixed:
        # An existing scan may already have failed while the worker was digital-only.
        legacy_job = await db_session.get(ProcessingJob, delivery.job_id)
        assert legacy_job is not None
        legacy_job.status = JobStatus.FAILED
        legacy_job.failure_code = "OCR_REQUIRED"
        await db_session.commit()
        assert (await client.get(job_path, headers=admin)).json()["can_retry"]
        assert (await client.post(f"{job_path}/retry", headers=admin)).status_code == 202
        retried = _delivery(publisher)
        assert retried.generation == delivery.generation + 1
        delivery = retried
    await process_delivery(db_session, delivery, storage_path=tmp_path)
    expected = [(1, "Recognized words from scanned page 1")]
    if mixed:
        expected += [
            (2, "Second digital page"),
            (3, ""),
            (4, "Recognized words from scanned page 4"),
        ]
    else:
        expected += [(2, "Recognized words from scanned page 2")]

    pages = (await db_session.scalars(select(ExtractedPage).order_by(ExtractedPage.position))).all()
    assert [(page.page_number, page.text) for page in pages] == expected
    assert [page.position for page in pages] == list(range(1, len(expected) + 1))
    assert all(page.document_id == document_id for page in pages)
    assert rendered == ([1, 4] if mixed else [1, 2])
    assert scratch and all(not directory.exists() for directory in scratch)
    job = await client.get(job_path, headers=admin)
    assert job.json()["status"] == "succeeded"


@pytest.mark.parametrize(
    ("tool", "error_type", "failure_code", "can_retry"),
    [
        ("pdftoppm", FileNotFoundError, "OCR_UNAVAILABLE", True),
        ("pdftoppm", subprocess.CalledProcessError, "OCR_RENDER_FAILED", False),
        ("tesseract", subprocess.CalledProcessError, "OCR_FAILED", True),
        ("tesseract", subprocess.TimeoutExpired, "OCR_TIMEOUT", True),
    ],
)
async def test_worker_reports_safe_ocr_failures_without_storing_partial_text(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
    publisher: Mock,
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
    error_type: type[Exception],
    failure_code: str,
    can_retry: bool,
) -> None:
    org_id = _org_id(seed_data["org_a"])
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    admin = await _login(client, "admin@acme.example.com")
    secret = "private OCR diagnostic and document text"
    scratch = []

    def run_tool(command, *, cwd, **options):
        scratch.append(cwd)
        if command[0] == tool:
            if error_type is FileNotFoundError:
                raise FileNotFoundError(secret)
            if error_type is subprocess.TimeoutExpired:
                raise subprocess.TimeoutExpired(command, 1, stderr=secret.encode())
            raise subprocess.CalledProcessError(2, command, stderr=secret.encode())
        (cwd / f"{command[-1]}.pgm").write_bytes(b"image")

    monkeypatch.setattr(ocr.subprocess, "run", run_tool)
    original = _scan_pdf(mixed=True)
    await _upload(client, org_id, owner, PDF, original)
    delivery = _delivery(publisher)
    await process_delivery(db_session, delivery, storage_path=tmp_path)
    status = await client.get(
        f"/api/v1/organizations/{org_id}/ingestion/jobs/{delivery.job_id}", headers=admin
    )
    assert status.status_code == 200
    assert status.json()["status"] == "failed"
    assert status.json()["failure_code"] == failure_code
    assert status.json()["can_retry"] is can_retry
    assert secret not in status.text and str(tmp_path) not in status.text
    assert publisher.call_count == 1
    assert (await db_session.scalars(select(ExtractedPage))).all() == []
    assert scratch and all(not directory.exists() for directory in scratch)
    (stored,) = tmp_path.iterdir()
    assert stored.read_bytes() == original


def test_chunks_keep_exact_source_offsets_and_overlap(
    embedding_provider: TestEmbeddingProvider,
) -> None:
    text = "  Café cover applies to property and records."
    chunks = build_index(
        [PageText(4, text), PageText(5, ""), PageText(6, "Another source.")],
        provider=embedding_provider,
        size=3,
        overlap=1,
    )
    assert [chunk.source.text for chunk in chunks] == [
        "Café cover applies",
        "applies to property",
        "property and records.",
        "Another source.",
    ]
    assert [chunk.source.page_position for chunk in chunks] == [1, 1, 1, 3]
    assert all(
        chunk.source.text == text[chunk.source.start : chunk.source.end]
        for chunk in chunks
        if chunk.source.page_position == 1
    )


def test_chunking_tokenizes_large_pages_in_bounded_windows(
    embedding_provider: TestEmbeddingProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = " ".join(f"word{index:04}" for index in range(4000))
    offsets = Mock(wraps=embedding_provider.token_offsets)
    monkeypatch.setattr(embedding_provider, "token_offsets", offsets)
    chunks = build_index(
        [PageText(3, source)],
        provider=embedding_provider,
        size=192,
        overlap=32,
    )
    assert chunks[0].source.start == 0 and chunks[-1].source.end == len(source)
    assert all(
        previous.source.end >= following.source.start for previous, following in pairwise(chunks)
    )
    assert offsets.call_count < len(chunks)
    assert all(len(call.args[0]) <= 8192 for call in offsets.call_args_list)


@pytest.mark.parametrize("value", [None, [], [1.0], [0.0] * 384, [float("nan")] * 384])
def test_index_rejects_incompatible_profiles_and_invalid_vectors(
    embedding_provider: TestEmbeddingProvider,
    monkeypatch: pytest.MonkeyPatch,
    value: list[float] | None,
) -> None:
    if value is None:
        embedding_provider.profile = ("other-model", INDEX_PROFILE[1], INDEX_PROFILE[2])
    else:
        vectors = [] if not value else [value]
        monkeypatch.setattr(embedding_provider, "encode_batch", lambda texts: vectors)
    with pytest.raises(IndexingError, match="EMBEDDING_INCOMPATIBLE"):
        build_index([PageText(1, "An example.")], provider=embedding_provider, size=3, overlap=1)


async def test_admin_reprocessing_replaces_index_and_denies_stale_deliveries(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    seed_data: dict[str, object],
    tmp_path: Path,
    publisher: Mock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    org_id = _org_id(seed_data["org_a"])
    test_settings.local_storage_path = str(tmp_path)
    owner = await _login(client, "emp@acme.example.com")
    admin = await _login(client, "admin@acme.example.com")
    monkeypatch.setattr(
        "app.modules.ingestion.service.get_settings",
        lambda: Settings(chunk_size_tokens=2, chunk_overlap_tokens=1),
    )
    document_id = await _upload(client, org_id, owner, PDF, _text_pdf())
    delivery = _delivery(publisher)
    await process_delivery(db_session, delivery, storage_path=tmp_path)
    ordered_chunks = select(DocumentChunk).order_by(DocumentChunk.position)
    old_chunks = (await db_session.scalars(ordered_chunks)).all()
    assert [chunk.text for chunk in old_chunks] == [
        "First digital",
        "digital page",
        "Second digital",
        "digital page",
    ]
    path = f"/api/v1/organizations/{org_id}/ingestion/jobs/{delivery.job_id}/reprocess"
    assert (await client.post(path, headers=owner)).status_code == 403
    assert (await client.post(path, headers=admin)).status_code == 202
    assert (await client.post(path, headers=admin)).status_code == 409
    rebuilt = _delivery(publisher)
    assert rebuilt.generation > delivery.generation
    assert (await db_session.scalars(ordered_chunks)).all() == []

    await process_delivery(db_session, delivery, storage_path=tmp_path)
    assert (await db_session.scalars(ordered_chunks)).all() == []
    monkeypatch.setattr("app.modules.ingestion.service.get_settings", Settings)
    await process_delivery(db_session, rebuilt, storage_path=tmp_path)
    await process_delivery(db_session, rebuilt, storage_path=tmp_path)
    chunks = (await db_session.scalars(ordered_chunks)).all()
    assert [(chunk.position, chunk.text) for chunk in chunks] == [
        (1, "First digital page"),
        (2, "Second digital page"),
    ]
    assert all(chunk.document_id == document_id for chunk in chunks)
    assert len((await db_session.scalars(select(ExtractedPage))).all()) == 2
    for field, value in (("embedding_revision", "incompatible"), ("source_position", 99)):
        with pytest.raises(IntegrityError):
            async with db_session.begin_nested():
                target = await db_session.get(DocumentChunk, (org_id, document_id, 1))
                assert target is not None
                setattr(target, field, value)
                await db_session.flush()
