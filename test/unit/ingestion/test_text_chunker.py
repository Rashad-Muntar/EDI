
from edi.modules.ingestion.infrastructure.extractors.pdf_extractor import (
    ExtractedDocument,
    ExtractedPage,
)

from edi.modules.ingestion.infrastructure.processors.text_chunker import (
    TextChunker,
)


def test_chunker_preserves_page_numbers():
    document = ExtractedDocument(
        filename="sample.pdf",
        page_count=2,
        pages=[
            ExtractedPage(1, "First page content."),
            ExtractedPage(2, "Second page content."),
        ],
        metadata={},
    )

    chunks = TextChunker().chunk_document(document)

    assert len(chunks) == 2
    assert chunks[0].page_number == 1
    assert chunks[1].page_number == 2


def test_chunker_respects_maximum_token_size():
    document = ExtractedDocument(
        filename="sample.pdf",
        page_count=1,
        pages=[
            ExtractedPage(
                1,
                " ".join(["Insurance policy clause."] * 300),
            )
        ],
        metadata={},
    )

    chunker = TextChunker(
        target_tokens=100,
        max_tokens=120,
        overlap_tokens=20,
        min_tokens=10,
    )

    chunks = chunker.chunk_document(document)

    assert len(chunks) > 1
    assert all(chunk.token_count <= 120 for chunk in chunks)


def test_chunker_assigns_unique_indexes():
    document = ExtractedDocument(
        filename="sample.pdf",
        page_count=1,
        pages=[
            ExtractedPage(
                1,
                " ".join(["This is a policy clause."] * 200),
            )
        ],
        metadata={},
    )

    chunks = TextChunker().chunk_document(document)

    indexes = [chunk.chunk_index for chunk in chunks]

    assert len(indexes) == len(set(indexes))
    assert indexes == list(range(len(chunks)))
