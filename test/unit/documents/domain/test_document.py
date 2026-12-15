from uuid import uuid4

import pytest

from edi.modules.documents.domain.entities.document import Document
from edi.modules.documents.domain.value_objects.document_status import (
    DocumentStatus,
)


def create_document() -> Document:
    return Document(
        id=uuid4(),
        filename="motor_policy.pdf",
        file_type="application/pdf",
        sha256="abc123",
    )


def test_document_starts_as_uploaded():
    document = create_document()

    assert document.status == DocumentStatus.UPLOADED


def test_document_can_start_processing():
    document = create_document()

    document.start_processing()

    assert document.status == DocumentStatus.PROCESSING


def test_document_can_be_marked_processed():
    document = create_document()
    document.start_processing()

    document.mark_processed(page_count=11)

    assert document.status == DocumentStatus.PROCESSED
    assert document.page_count == 11


def test_document_cannot_be_processed_without_processing():
    document = create_document()

    with pytest.raises(ValueError):
        document.mark_processed(page_count=11)


def test_document_can_be_marked_failed():
    document = create_document()
    document.start_processing()

    document.mark_failed("PDF extraction failed")

    assert document.status == DocumentStatus.FAILED
    assert document.failure_reason == "PDF extraction failed"


def test_document_can_be_deleted():
    document = create_document()

    document.mark_deleted()

    assert document.status == DocumentStatus.DELETED