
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


file_path = Path(
    "dataset/raw/motor/"
    "star_assurance_private_motor_comprehensive_policy.pdf"
)

document = extract_pdf(file_path)
document = clean_document(document)

chunker = TextChunker()
chunks = chunker.chunk_document(document)

print(f"Document: {document.filename}")
print(f"Total pages: {document.page_count}")
print(f"Total chunks: {len(chunks)}")

for chunk in chunks:
    print("\n" + "=" * 70)
    print(f"CHUNK: {chunk.chunk_index}")
    print(f"PAGE: {chunk.page_number}")
    print(f"TOKENS: {chunk.token_count}")
    print("-" * 70)
    print(chunk.content)
