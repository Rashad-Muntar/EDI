
import re
from dataclasses import dataclass

import tiktoken

from edi.modules.ingestion.infrastructure.extractors.pdf_extractor import (
    ExtractedDocument,
)


@dataclass(frozen=True)
class DocumentChunk:
    chunk_index: int
    page_number: int
    content: str
    token_count: int


class TextChunker:
    def __init__(
        self,
        target_tokens: int = 350,
        max_tokens: int = 450,
        overlap_tokens: int = 50,
        min_tokens: int = 50,
    ):
        if min_tokens <= 0:
            raise ValueError("min_tokens must be positive.")

        if not (min_tokens <= target_tokens <= max_tokens):
            raise ValueError(
                "Expected min_tokens <= target_tokens <= max_tokens."
            )

        if overlap_tokens < 0 or overlap_tokens >= target_tokens:
            raise ValueError(
                "overlap_tokens must be non-negative and less than "
                "target_tokens."
            )

        self.target_tokens = target_tokens
        self.max_tokens = max_tokens
        self.overlap_tokens = overlap_tokens
        self.min_tokens = min_tokens

        self.encoder = tiktoken.get_encoding("cl100k_base")

    def _count_tokens(self, text: str) -> int:
        return len(self.encoder.encode(text))

    def _split_oversized_paragraph(self, paragraph: str) -> list[str]:
        """
        Split a paragraph that exceeds the maximum size.

        Prefer sentence boundaries, then fall back to token windows
        for exceptionally long sentences.
        """
        sentences = re.split(r"(?<=[.!?])\s+", paragraph.strip())

        pieces = []
        current = ""

        for sentence in sentences:
            candidate = f"{current} {sentence}".strip()

            if self._count_tokens(candidate) <= self.max_tokens:
                current = candidate
                continue

            if current:
                pieces.append(current)

            if self._count_tokens(sentence) <= self.max_tokens:
                current = sentence
                continue

            tokens = self.encoder.encode(sentence)

            for start in range(0, len(tokens), self.max_tokens):
                token_window = tokens[start:start + self.max_tokens]
                piece = self.encoder.decode(token_window).strip()

                if piece:
                    pieces.append(piece)

            current = ""

        if current:
            pieces.append(current)

        return pieces

    def _paragraphs(self, text: str) -> list[str]:
        return [
            paragraph.strip()
            for paragraph in re.split(r"\n\s*\n", text)
            if paragraph.strip()
        ]

    def _build_page_chunks(
        self,
        page_number: int,
        text: str,
    ) -> list[DocumentChunk]:
        paragraphs = self._paragraphs(text)

        # Split paragraphs that cannot fit in a single chunk.
        units = []

        for paragraph in paragraphs:
            if self._count_tokens(paragraph) > self.max_tokens:
                units.extend(
                    self._split_oversized_paragraph(paragraph)
                )
            else:
                units.append(paragraph)

        chunks = []
        current_parts = []
        current_tokens = 0

        def flush():
            nonlocal current_parts, current_tokens

            if not current_parts:
                return

            content = "\n\n".join(current_parts).strip()
            token_count = self._count_tokens(content)

            chunks.append(
                DocumentChunk(
                    chunk_index=0,
                    page_number=page_number,
                    content=content,
                    token_count=token_count,
                )
            )

            current_parts = []
            current_tokens = 0

        for unit in units:
            unit_tokens = self._count_tokens(unit)

            if current_parts and (
                current_tokens + unit_tokens > self.target_tokens
            ):
                previous_parts = current_parts[:]
                flush()

                # Carry a small amount of context into the next chunk.
                overlap_parts = []

                for part in reversed(previous_parts):
                    candidate = [part] + overlap_parts
                    candidate_tokens = self._count_tokens(
                        "\n\n".join(candidate)
                    )

                    if candidate_tokens > self.overlap_tokens:
                        break

                    overlap_parts = candidate

                current_parts = overlap_parts
                current_tokens = self._count_tokens(
                    "\n\n".join(current_parts)
                )

            if unit_tokens > self.max_tokens:
                raise ValueError(
                    "Internal error: an oversized unit was not split."
                )

            if current_parts and (
                current_tokens + unit_tokens > self.max_tokens
            ):
                flush()

            current_parts.append(unit)
            current_tokens = self._count_tokens(
                "\n\n".join(current_parts)
            )

        flush()

        # Assign chunk indexes within this page.
        return [
            DocumentChunk(
                chunk_index=index,
                page_number=chunk.page_number,
                content=chunk.content,
                token_count=chunk.token_count,
            )
            for index, chunk in enumerate(chunks)
        ]

    def chunk_document(
        self,
        document: ExtractedDocument,
    ) -> list[DocumentChunk]:
        all_chunks = []

        for page in document.pages:
            page_chunks = self._build_page_chunks(
                page_number=page.page_number,
                text=page.text,
            )

            all_chunks.extend(page_chunks)

        # Assign globally unique indexes within this document.
        return [
            DocumentChunk(
                chunk_index=index,
                page_number=chunk.page_number,
                content=chunk.content,
                token_count=chunk.token_count,
            )
            for index, chunk in enumerate(all_chunks)
        ]


