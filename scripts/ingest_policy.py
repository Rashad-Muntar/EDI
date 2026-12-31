
from pathlib import Path

from edi.infrastructure.database.session import SessionLocal
from edi.modules.ingestion.application.services.document_ingestion_service import (
    DocumentIngestionService,
)


POLICY_PATH = Path(
    "dataset/raw/motor/star_assurance_private_motor_comprehensive_policy.pdf"
)


def main():
    with SessionLocal.begin() as session:
        ingestion_service = DocumentIngestionService(session)

        document = ingestion_service.ingest_pdf(POLICY_PATH)

        print("\nDocument successfully ingested!")
        print(f"Document ID: {document.id}")
        print(f"Filename: {document.filename}")
        print(f"Pages: {document.page_count}")
        print(f"Chunks saved: {len(document.chunks)}")


if __name__ == "__main__":
    main()
