
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class SourceReference:
    document_id: UUID
    filename: str
    page_number: int
    chunk_index: int
    semantic_rank: int | None = None
    similarity: float | None = None
    is_match: bool = False


