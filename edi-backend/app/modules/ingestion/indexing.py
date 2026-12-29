from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol, cast

from billiard.exceptions import SoftTimeLimitExceeded

from app.core.config import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL,
    EMBEDDING_REVISION,
    MAX_CHUNK_TOKENS,
    get_settings,
)
from app.modules.ingestion.extraction import PageText

INDEX_PROFILE = (EMBEDDING_MODEL, EMBEDDING_REVISION, EMBEDDING_DIMENSIONS)
SOURCE_WINDOW = 8192
EMBEDDING_BATCH_SIZE = 32


class IndexingError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class EmbeddingProvider(Protocol):
    profile: tuple[str, str, int]

    def token_offsets(self, text: str) -> list[tuple[int, int]]: ...

    def encode_batch(self, texts: list[str]) -> list[list[float]]: ...


class SentenceTransformerProvider:
    def __init__(
        self, model_name: str, revision: str, cache: str | None, *, download: bool
    ) -> None:
        try:
            from sentence_transformers import SentenceTransformer
            from torch import set_num_threads

            set_num_threads(1)
            self.model = SentenceTransformer(
                model_name,
                revision=revision,
                cache_folder=cache,
                device="cpu",
                trust_remote_code=False,
                local_files_only=not download,
                model_kwargs={"use_safetensors": True},
            )
        except SoftTimeLimitExceeded:
            raise
        except Exception:
            # Dependency exceptions can contain paths, model cache credentials, or source text.
            raise IndexingError("EMBEDDING_UNAVAILABLE") from None

        dimensions = self.model.get_embedding_dimension()
        self.max_sequence_length = self.model.max_seq_length or 0
        if (
            dimensions != EMBEDDING_DIMENSIONS
            or not self.model.tokenizer.is_fast
            or self.max_sequence_length < MAX_CHUNK_TOKENS + 2
        ):
            raise IndexingError("EMBEDDING_INCOMPATIBLE")
        self.profile = (model_name, revision, EMBEDDING_DIMENSIONS)

    def token_offsets(self, text: str) -> list[tuple[int, int]]:
        try:
            offsets = self.model.tokenizer(
                text,
                add_special_tokens=False,
                return_offsets_mapping=True,
                truncation=False,
                verbose=False,
            )["offset_mapping"]
        except SoftTimeLimitExceeded:
            raise
        except Exception:
            raise IndexingError("EMBEDDING_UNAVAILABLE") from None
        return cast(list[tuple[int, int]], offsets)

    def encode_batch(self, texts: list[str]) -> list[list[float]]:
        try:
            encoded = self.model.tokenizer(texts, add_special_tokens=True, truncation=False)
            if any(len(tokens) > self.max_sequence_length for tokens in encoded["input_ids"]):
                raise IndexingError("EMBEDDING_INPUT_LIMIT")
            vectors = self.model.encode(
                texts,
                batch_size=EMBEDDING_BATCH_SIZE,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
            return cast(list[list[float]], vectors.tolist())
        except (IndexingError, SoftTimeLimitExceeded):
            raise
        except Exception:
            raise IndexingError("EMBEDDING_UNAVAILABLE") from None


@lru_cache(maxsize=1)
def _load_provider(
    model: str, revision: str, cache: str | None, *, download: bool
) -> SentenceTransformerProvider:
    if (model, revision, EMBEDDING_DIMENSIONS) != INDEX_PROFILE:
        raise IndexingError("EMBEDDING_INCOMPATIBLE")
    return SentenceTransformerProvider(model, revision, cache, download=download)


def get_embedding_provider(*, download: bool = False) -> EmbeddingProvider:
    settings = get_settings()
    return _load_provider(
        settings.embedding_model,
        settings.embedding_revision,
        settings.embedding_cache_path,
        download=download,
    )


def _validate_embeddings(vectors: list[list[float]], expected_count: int) -> None:
    if len(vectors) != expected_count or any(
        len(vector) != EMBEDDING_DIMENSIONS
        or not all(math.isfinite(value) for value in vector)
        or not any(vector)
        for vector in vectors
    ):
        raise IndexingError("EMBEDDING_INCOMPATIBLE")


def embed_search_query(query: str) -> list[float]:
    provider = get_embedding_provider()
    if provider.profile != INDEX_PROFILE:
        raise IndexingError("EMBEDDING_INCOMPATIBLE")
    vectors = provider.encode_batch([query])
    _validate_embeddings(vectors, 1)
    return vectors[0]


@dataclass(frozen=True)
class ChunkSource:
    page_position: int
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class IndexedChunk:
    source: ChunkSource
    embedding: list[float]


def _page_chunks(
    text: str, position: int, provider: EmbeddingProvider, size: int, overlap: int
) -> Iterator[ChunkSource]:
    cursor = 0
    while cursor < len(text):
        # Bound tokenizer memory even when a DOCX contributes one very large source.
        window = text[cursor : cursor + SOURCE_WINDOW]
        final_window = cursor + len(window) == len(text)
        offsets = provider.token_offsets(window)
        if not offsets:
            cursor += len(window)
            continue
        next_token = 0
        while next_token < len(offsets):
            stop = min(next_token + size, len(offsets))
            # Carry the short tail into the next window so its next chunk stays full.
            if not final_window and next_token > 0 and stop - next_token < size:
                break
            start = cursor + offsets[next_token][0]
            end = cursor + offsets[stop - 1][1]
            if start < end:
                yield ChunkSource(position, start, end, text[start:end])
            if stop == len(offsets):
                if final_window:
                    return
                next_token = max(next_token + 1, stop - overlap)
                break
            next_token += size - overlap
        step = offsets[next_token][0] if next_token < len(offsets) else len(window)
        cursor += max(1, step)


def build_index(
    pages: list[PageText], *, provider: EmbeddingProvider, size: int, overlap: int
) -> list[IndexedChunk]:
    if provider.profile != INDEX_PROFILE:
        raise IndexingError("EMBEDDING_INCOMPATIBLE")
    if not 0 <= overlap < size <= MAX_CHUNK_TOKENS:
        raise IndexingError("EMBEDDING_INPUT_LIMIT")

    sources = [
        chunk
        for position, page in enumerate(pages, start=1)
        for chunk in _page_chunks(page.text, position, provider, size, overlap)
    ]
    if not sources:
        raise IndexingError("NO_INDEXABLE_TEXT")

    chunks: list[IndexedChunk] = []
    for offset in range(0, len(sources), EMBEDDING_BATCH_SIZE):
        batch = sources[offset : offset + EMBEDDING_BATCH_SIZE]
        vectors = provider.encode_batch([source.text for source in batch])
        _validate_embeddings(vectors, len(batch))
        chunks.extend(
            IndexedChunk(source, vector) for source, vector in zip(batch, vectors, strict=True)
        )
    return chunks
