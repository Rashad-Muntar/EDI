from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from edi.modules.documents.domain.value_objects.document_status import (
    DocumentStatus,
)


@dataclass
class Document:
    id: UUID
    filename: str
    file_type: str
    sha256: str
    status: DocumentStatus = DocumentStatus.UPLOADED
    page_count: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None
    failure_reason: str | None = None

    def __post_init__(self) -> None:
        now = datetime.now(timezone.utc)

        if self.created_at is None:
            self.created_at = now

        if self.updated_at is None:
            self.updated_at = now

        if not self.filename.strip():
            raise ValueError("Document filename cannot be empty.")

        if not self.sha256.strip():
            raise ValueError("Document checksum cannot be empty.")

    def start_processing(self) -> None:
        if self.status != DocumentStatus.UPLOADED:
            raise ValueError(
                "Only uploaded documents can start processing."
            )

        self.status = DocumentStatus.PROCESSING
        self._update_timestamp()

    def mark_processed(self, page_count: int) -> None:
        if self.status != DocumentStatus.PROCESSING:
            raise ValueError(
                "Only processing documents can be marked as processed."
            )

        if page_count < 0:
            raise ValueError("Page count cannot be negative.")

        self.page_count = page_count
        self.status = DocumentStatus.PROCESSED
        self.failure_reason = None
        self._update_timestamp()

    def mark_failed(self, reason: str) -> None:
        if self.status != DocumentStatus.PROCESSING:
            raise ValueError(
                "Only processing documents can be marked as failed."
            )

        if not reason.strip():
            raise ValueError("Failure reason cannot be empty.")

        self.status = DocumentStatus.FAILED
        self.failure_reason = reason
        self._update_timestamp()

    def mark_deleted(self) -> None:
        if self.status == DocumentStatus.DELETED:
            raise ValueError("Document is already deleted.")

        self.status = DocumentStatus.DELETED
        self._update_timestamp()

    def _update_timestamp(self) -> None:
        self.updated_at = datetime.now(timezone.utc)