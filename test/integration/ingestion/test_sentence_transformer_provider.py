
import pytest

from edi.modules.ingestion.infrastructure.embeddings.sentence_transformer_provider import (
    SentenceTransformerProvider,
)


@pytest.fixture(scope="module")
def embedding_provider():
    return SentenceTransformerProvider()


def test_generates_embedding_with_correct_dimension(
    embedding_provider,
):
    embedding = embedding_provider.embed_text(
        "The policy covers theft of the insured vehicle."
    )

    assert len(embedding) == 384


def test_embedding_values_are_normalized(embedding_provider):
    embedding = embedding_provider.embed_text(
        "The policy covers accidental damage."
    )

    magnitude = sum(value ** 2 for value in embedding) ** 0.5

    assert magnitude == pytest.approx(1.0, abs=1e-5)


def test_generates_multiple_embeddings(embedding_provider):
    embeddings = embedding_provider.embed_texts([
        "The policy covers theft.",
        "The policy excludes mechanical breakdown.",
    ])

    assert len(embeddings) == 2
    assert all(len(embedding) == 384 for embedding in embeddings)


def test_rejects_empty_text(embedding_provider):
    with pytest.raises(ValueError):
        embedding_provider.embed_text("   ")
