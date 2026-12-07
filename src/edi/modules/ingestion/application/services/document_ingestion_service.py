
from pathlib import Path

from sqlalchemy.orm import Session

from edi.modules.ingestion.infrastructure.extractors.pdf_extractor import (
    extract_pdf,
)
from edi.modules.ingestion.infrastructure.processors.text_cleaner import (
    clean_document,
)
from edi.modules.ingestion.infrastructure.processors.text_chunker import (
    TextChunker,
)
from edi.modules.ingestion.infrastructure.embeddings.sentence_transformer_provider import (
    SentenceTransformerProvider,
)
from edi.modules.ingestion.infrastructure.persistence.models import DocumentModel
from edi.modules.ingestion.infrastructure.persistence.repositories.document_repository import (
    DocumentRepository,
)


class DocumentIngestionService:

    def __init__(
        self,
        session: Session,
        chunker: TextChunker | None = None,
        embedding_provider: SentenceTransformerProvider | None = None,
    ):
        self.repository = DocumentRepository(session)
        self.chunker = chunker or TextChunker()
        self.embedding_provider = (
            embedding_provider or SentenceTransformerProvider()
        )

    def ingest_pdf(self, file_path: Path) -> DocumentModel:
        """
        Extract, clean, chunk, embed and persist a PDF document.
        """

        if not file_path.exists():
            raise FileNotFoundError(
                f"Document not found: {file_path}"
            )

        if not file_path.is_file():
            raise ValueError(
                f"Expected a file, received: {file_path}"
            )

        if file_path.suffix.lower() != ".pdf":
            raise ValueError(
                "Only PDF documents are currently supported."
            )

        # 1. Extract text from the PDF.
        extracted_document = extract_pdf(file_path)

        # 2. Clean extracted text.
        cleaned_document = clean_document(extracted_document)

        # 3. Split the document into chunks.
        chunks = self.chunker.chunk_document(cleaned_document)

        if not chunks:
            raise ValueError(
                "No usable text chunks were generated from the document."
            )

        # 4. Generate embeddings for all chunks.
        embeddings = self.embedding_provider.embed_texts(
            [chunk.content for chunk in chunks]
        )

        # 5. Persist the document, chunks and embeddings.
        document = self.repository.save_document_with_chunks(
            filename=file_path.name,
            file_type="pdf",
            page_count=cleaned_document.page_count,
            chunks=chunks,
            embeddings=embeddings,
        )

        return document
