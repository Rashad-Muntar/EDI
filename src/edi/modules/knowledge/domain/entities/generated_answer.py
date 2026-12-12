
from dataclasses import dataclass

from edi.modules.retrieval.domain.entities.source_reference import (
    SourceReference,
)

from edi.modules.knowledge.domain.entities.answer_citation import (
    AnswerCitation,
)


@dataclass(frozen=True)
class GeneratedAnswer:
    answer: str
    citations: list[AnswerCitation]
    sources: list[SourceReference]


