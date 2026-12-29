from __future__ import annotations

import zlib
from pathlib import PurePosixPath
from typing import BinaryIO
from urllib.parse import unquote
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.errors import AppError, ValidationError

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_CONTENT_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_RELATIONSHIPS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_OFFICE_RELATIONSHIPS = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
    "http://purl.oclc.org/ooxml/officeDocument/relationships/officeDocument",
)
_WORD_NS = (
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
)
_DOCX_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_DOCX_EXPANSION_LIMIT = 100 * 1024 * 1024
_PACKAGE_METADATA_LIMIT = 1024 * 1024


def upload_content_type(filename: str, header: str) -> str:
    if (
        filename != filename.strip()
        or any(char in '<>:"/\\|?*' or ord(char) < 32 or ord(char) == 127 for char in filename)
    ):
        raise ValidationError("Invalid filename.", code="INVALID_DOCUMENT_FILENAME")

    expected = {".pdf": PDF, ".docx": DOCX}.get(PurePosixPath(filename).suffix.lower())
    if expected is None or header.split(";", 1)[0].strip().lower() != expected:
        raise AppError(
            "Upload a PDF or DOCX with the matching Content-Type.",
            code="UNSUPPORTED_DOCUMENT_TYPE",
            status_code=415,
        )
    return expected


def validate_document(file: BinaryIO, content_type: str) -> None:
    try:
        if content_type == PDF:
            _validate_pdf(file)
        else:
            _validate_docx(file)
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
        raise ValidationError(
            "The file is empty, malformed, or cannot be read as the declared format.",
            code="INVALID_DOCUMENT_CONTENT",
        ) from exc


def _validate_pdf(file: BinaryIO) -> None:
    if not file.read(8).startswith(b"%PDF-"):
        raise ValueError("Missing PDF signature")
    file.seek(0)
    reader = PdfReader(file, strict=True)
    if reader.is_encrypted or len(reader.pages) == 0:
        raise ValueError("Encrypted PDF or missing pages")


class _PackageXml(ElementTree.TreeBuilder):
    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise ValueError("Document type declarations are unsupported")


def _package_xml(archive: ZipFile, name: str) -> ElementTree.Element:
    if archive.getinfo(name).file_size > _PACKAGE_METADATA_LIMIT:
        raise ValueError("Oversized DOCX package metadata")
    return ElementTree.fromstring(
        archive.read(name), parser=ElementTree.XMLParser(target=_PackageXml())
    )


class _WordDocument:
    """Read the document structure without keeping its text or XML tree in memory."""

    def __init__(self) -> None:
        self.depth = 0
        self.body_tag = ""
        self.has_body = False

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        if self.depth == 0:
            namespace = tag.removesuffix("}document").removeprefix("{")
            if namespace not in _WORD_NS:
                raise ValueError("Invalid Word document root")
            self.body_tag = f"{{{namespace}}}body"
        elif self.depth == 1 and tag == self.body_tag:
            self.has_body = True
        self.depth += 1

    def end(self, tag: str) -> None:
        self.depth -= 1

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise ValueError("Document type declarations are unsupported")

    def close(self) -> None:
        if not self.has_body:
            raise ValueError("Missing Word document body")


def docx_document_part(archive: ZipFile) -> str:
    relationships = _package_xml(archive, "_rels/.rels")
    main_parts = [
        unquote(rel.attrib["Target"]).removeprefix("/")
        for rel in relationships.findall(f"{{{_RELATIONSHIPS_NS}}}Relationship")
        if rel.get("Type") in _OFFICE_RELATIONSHIPS and rel.get("TargetMode") != "External"
    ]
    if len(main_parts) != 1:
        raise ValueError("Missing or ambiguous Word document part")
    main = main_parts[0]
    if any(part in {"", ".", ".."} for part in main.split("/")) or "\\" in main:
        raise ValueError("Invalid Word document part")

    content_types = _package_xml(archive, "[Content_Types].xml")
    if not any(
        unquote(part.get("PartName", "")) == f"/{main}"
        and part.get("ContentType") == _DOCX_MAIN
        for part in content_types.findall(f"{{{_CONTENT_TYPES_NS}}}Override")
    ):
        raise ValueError("Missing DOCX content type")
    return main


def _validate_docx(file: BinaryIO) -> None:
    if file.read(4) != b"PK\x03\x04":
        raise ValueError("Missing DOCX ZIP signature")
    file.seek(0)
    with ZipFile(file) as archive:
        entries = archive.infolist()
        if (
            sum(entry.file_size for entry in entries) > _DOCX_EXPANSION_LIMIT
            or len({entry.filename for entry in entries}) != len(entries)
            or any(
                entry.flag_bits & 1 or entry.compress_type not in {ZIP_STORED, ZIP_DEFLATED}
                for entry in entries
            )
        ):
            raise ValueError("Unsupported DOCX archive")

        parser = ElementTree.XMLParser(target=_WordDocument())
        with archive.open(docx_document_part(archive)) as document:
            while chunk := document.read(64 * 1024):
                parser.feed(chunk)
        parser.close()
        if archive.testzip() is not None:
            raise ValueError("Corrupt DOCX archive")
