
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class RetrievedChunk:
    id: UUID
    document_id: UUID
    filename: str
    chunk_index: int
    page_number: int
    content: str
    token_count: int

    # Retrieval metadata
    similarity: float | None = None
    semantic_rank: int | None = None
    is_match: bool = False


