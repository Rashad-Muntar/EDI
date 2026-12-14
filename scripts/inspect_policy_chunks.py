
from sqlalchemy import select

from edi.infrastructure.database.session import SessionLocal
from edi.modules.ingestion.infrastructure.persistence.models import (
    DocumentChunkModel,
    DocumentModel,
)


RELEVANT_PAGES = [2, 3, 6, 9]

FILENAME = "star_assurance_private_motor_comprehensive_policy.pdf"


def main():
    with SessionLocal() as session:
        statement = (
            select(DocumentChunkModel)
            .join(
                DocumentModel,
                DocumentChunkModel.document_id == DocumentModel.id,
            )
            .where(
                DocumentModel.filename == FILENAME,
                DocumentChunkModel.page_number.in_(RELEVANT_PAGES),
            )
            .order_by(
                DocumentChunkModel.page_number,
                DocumentChunkModel.chunk_index,
            )
        )

        chunks = session.scalars(statement).all()

        for chunk in chunks:
            print("\n" + "=" * 80)
            print(f"PAGE: {chunk.page_number}")
            print(f"CHUNK INDEX: {chunk.chunk_index}")
            print(f"CHUNK ID: {chunk.id}")
            print("=" * 80)
            print(chunk.content)


if __name__ == "__main__":
    main()
