
import re
import unicodedata
from dataclasses import replace

from edi.modules.ingestion.infrastructure.extractors.pdf_extractor import (
    ExtractedDocument,
)


def clean_text(text: str) -> str:
    """
    Normalize extracted text without destroying document structure.
    """

    # Normalize different Unicode representations.
    text = unicodedata.normalize("NFC", text)

    # Remove null characters and soft hyphens.
    text = text.replace("\x00", "")
    text = text.replace("\u00ad", "")

    # Normalize line endings.
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Remove unwanted control characters, preserving tabs and newlines.
    text = "".join(
        character
        for character in text
        if character in ("\n", "\t")
        or unicodedata.category(character) != "Cc"
    )

    # Replace repeated spaces and tabs with a single space.
    text = re.sub(r"[^\S\n]+", " ", text)

    # Remove spaces at the beginning and end of each line.
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(lines)

    # Collapse excessive blank lines while preserving paragraph breaks.
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def clean_document(document: ExtractedDocument) -> ExtractedDocument:
    """
    Clean every page while preserving its page number and metadata.
    """

    cleaned_pages = [
        replace(page, text=clean_text(page.text))
        for page in document.pages
    ]

    return replace(document, pages=cleaned_pages)


