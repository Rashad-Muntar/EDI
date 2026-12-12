
from sqlalchemy import select
from sqlalchemy.orm import Session

from edi.modules.ingestion.infrastructure.persistence.models import (
    DocumentModel,
    DocumentChunkModel,
)
from edi.modules.ingestion.infrastructure.processors.text_chunker import (
    DocumentChunk,
)


class DocumentRepository:
    VECTOR_DIMENSION = 384

    def __init__(self, session: Session):
        self.session = session

    def get_by_sha256(self, sha256: str) -> DocumentModel | None:
        statement = select(DocumentModel).where(
            DocumentModel.sha256 == sha256
        )

        return self.session.scalar(statement)

    def save_document_with_chunks(
        self,
        filename: str,
        file_type: str,
        page_count: int,
        sha256: str,
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
    ) -> DocumentModel:

        if not chunks:
            raise ValueError("Cannot save a document without chunks.")

        if len(chunks) != len(embeddings):
            raise ValueError(
                "The number of chunks must match the number of embeddings."
            )

        for index, embedding in enumerate(embeddings):
            if len(embedding) != self.VECTOR_DIMENSION:
                raise ValueError(
                    f"Embedding at index {index} has {len(embedding)} "
                    f"dimensions. Expected {self.VECTOR_DIMENSION}."
                )

        document = DocumentModel(
            filename=filename,
            file_type=file_type,
            page_count=page_count,
            sha256=sha256,
        )

        self.session.add(document)
        self.session.flush()

        chunk_records = [
            DocumentChunkModel(
                document_id=document.id,
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                content=chunk.content,
                token_count=chunk.token_count,
                embedding=embedding,
            )
            for chunk, embedding in zip(chunks, embeddings, strict=True)
        ]

        self.session.add_all(chunk_records)
        self.session.flush()

        return document


