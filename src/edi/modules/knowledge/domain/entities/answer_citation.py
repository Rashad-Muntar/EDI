
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class AnswerCitation:
    document_id: UUID
    filename: str
    page_number: int
    chunk_indices: tuple[int, ...]


