
from dataclasses import dataclass
from pathlib import Path

import pymupdf


@dataclass(frozen=True)
class ExtractedPage:
    page_number: int
    text: str


@dataclass(frozen=True)
class ExtractedDocument:
    filename: str
    page_count: int
    pages: list[ExtractedPage]
    metadata: dict[str, str | None]


class PDFExtractionError(Exception):
    """Raised when a PDF cannot be extracted."""


def extract_pdf(file_path: Path) -> ExtractedDocument:
    """
    Extract text from a PDF while preserving page boundaries.

    Page numbers are 1-based so they match the numbers users
    see in a PDF reader.
    """
    if not file_path.exists():
        raise FileNotFoundError(f"PDF not found: {file_path}")

    if file_path.suffix.lower() != ".pdf":
        raise ValueError("The supplied file must be a PDF.")

    try:
        with pymupdf.open(file_path) as document:
            if document.is_encrypted:
                raise PDFExtractionError(
                    "The PDF is encrypted and requires a password."
                )

            pages = []

            for page_index, page in enumerate(document):
                text = page.get_text("text", sort=True).strip()

                pages.append(
                    ExtractedPage(
                        page_number=page_index + 1,
                        text=text,
                    )
                )

            metadata = document.metadata or {}

            return ExtractedDocument(
                filename=file_path.name,
                page_count=document.page_count,
                pages=pages,
                metadata={
                    "title": metadata.get("title"),
                    "author": metadata.get("author"),
                    "subject": metadata.get("subject"),
                },
            )

    except PDFExtractionError:
        raise
    except Exception as error:
        raise PDFExtractionError(
            f"Failed to extract PDF: {error}"
        ) from error


