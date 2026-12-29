from __future__ import annotations

import zlib
from contextlib import closing
from dataclasses import dataclass
from io import StringIO
from typing import BinaryIO
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.modules.documents.models.validation import DOCX, PDF, docx_document_part
from app.modules.ingestion.ocr import OcrError, recognize_pdf_pages

MAX_TEXT_CHARACTERS = 25 * 1024 * 1024
MIN_NATIVE_PDF_CHARACTERS = 20
WORD_NAMESPACES = {
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
}


class ExtractionError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class PageText:
    page_number: int | None
    text: str


class _WordText:
    def __init__(self) -> None:
        self.buffer = StringIO()
        self.in_text = False

    def _append(self, value: str) -> None:
        if self.buffer.tell() + len(value) > MAX_TEXT_CHARACTERS:
            raise ExtractionError("EXTRACTED_TEXT_LIMIT")
        self.buffer.write(value)

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        namespace, _, name = tag.removeprefix("{").partition("}")
        if namespace in WORD_NAMESPACES:
            if name == "t":
                self.in_text = True
            elif name in {"tab", "br", "cr"}:
                self._append("\t" if name == "tab" else "\n")

    def end(self, tag: str) -> None:
        namespace, _, name = tag.removeprefix("{").partition("}")
        if namespace in WORD_NAMESPACES:
            if name == "t":
                self.in_text = False
            elif name == "p":
                self._append("\n")

    def data(self, data: str) -> None:
        if self.in_text:
            self._append(data)

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise ExtractionError("INVALID_ORIGINAL")


def _pdf_pages(file: BinaryIO) -> list[PageText]:
    reader = PdfReader(file, strict=True)
    if reader.is_encrypted:
        raise ExtractionError("INVALID_ORIGINAL")
    pages = []
    scan_pages = []
    length = 0
    for page_number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").replace("\x00", "").strip()
        length += len(text)
        if length > MAX_TEXT_CHARACTERS:
            raise ExtractionError("EXTRACTED_TEXT_LIMIT")
        pages.append(PageText(page_number, text))
        if sum(char.isalnum() for char in text) < MIN_NATIVE_PDF_CHARACTERS and len(page.images):
            scan_pages.append(page_number)

    if scan_pages:
        recognitions = recognize_pdf_pages(file, scan_pages, text_limit=MAX_TEXT_CHARACTERS)
        with closing(recognitions) as scans:
            for page_number, text in scans:
                native = pages[page_number - 1].text
                if sum(char.isalnum() for char in text) > sum(char.isalnum() for char in native):
                    length += len(text) - len(native)
                    if length > MAX_TEXT_CHARACTERS:
                        raise ExtractionError("EXTRACTED_TEXT_LIMIT")
                    pages[page_number - 1] = PageText(page_number, text)

    if not any(page.text for page in pages):
        raise ExtractionError("NO_EXTRACTABLE_TEXT")
    return pages


def extract_text(file: BinaryIO, content_type: str) -> list[PageText]:
    try:
        if content_type == PDF:
            return _pdf_pages(file)
        if content_type == DOCX:
            target = _WordText()
            parser = ElementTree.XMLParser(target=target)
            with ZipFile(file) as archive, archive.open(docx_document_part(archive)) as document:
                while chunk := document.read(64 * 1024):
                    parser.feed(chunk)
            parser.close()
            text = target.buffer.getvalue().strip()
            if not text:
                raise ExtractionError("NO_EXTRACTABLE_TEXT")
            return [PageText(None, text)]
    except OcrError as exc:
        raise ExtractionError(exc.code) from None
    except (
        BadZipFile,
        ElementTree.ParseError,
        EOFError,
        IndexError,
        KeyError,
        NotImplementedError,
        OverflowError,
        PdfReadError,
        RecursionError,
        RuntimeError,
        TypeError,
        ValueError,
        zlib.error,
    ) as exc:
        raise ExtractionError("INVALID_ORIGINAL") from exc
    raise ExtractionError("INVALID_ORIGINAL")
