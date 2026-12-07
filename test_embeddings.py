
from pathlib import Path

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


file_path = Path(
    "dataset/raw/motor/"
    "star_assurance_private_motor_comprehensive_policy.pdf"
)

document = clean_document(extract_pdf(file_path))
chunks = TextChunker().chunk_document(document)

embedding_provider = SentenceTransformerProvider()

embeddings = embedding_provider.embed_texts(
    [chunk.content for chunk in chunks]
)

print(f"Total chunks: {len(chunks)}")
print(f"Total embeddings: {len(embeddings)}")
print(f"Embedding dimensions: {len(embeddings[0])}")

print("\nFirst embedding:")
print(embeddings[0][:10])
