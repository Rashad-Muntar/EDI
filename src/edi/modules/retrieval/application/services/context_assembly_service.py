
from dataclasses import dataclass

from edi.modules.retrieval.domain.entities.retrieved_chunk import (
    RetrievedChunk,
)
from edi.modules.retrieval.domain.entities.source_reference import (
    SourceReference,
)


@dataclass(frozen=True)
class AssembledContext:
    content: str
    sources: list[SourceReference]
    chunk_count: int
    total_tokens: int



class ContextAssemblyService:

    def assemble(
        self,
        chunks: list[RetrievedChunk],
        max_tokens: int = 2000,
    ) -> AssembledContext:

        if max_tokens <= 0:
            raise ValueError("Maximum context tokens must be greater than zero.")

        if not chunks:
            return AssembledContext(
                content="",
                sources=[],
                chunk_count=0,
                total_tokens=0,
            )

        context_parts = []
        sources = []
        seen_ids = set()
        total_tokens = 0

        for chunk in chunks:
            if chunk.id in seen_ids:
                continue

            # Don't exceed the context token budget.
            if total_tokens + chunk.token_count > max_tokens:
                continue

            seen_ids.add(chunk.id)
            total_tokens += chunk.token_count

            context_parts.append(
                f"""
    [Source: {chunk.filename}
    Page: {chunk.page_number}
    Chunk: {chunk.chunk_index}]

    {chunk.content.strip()}
    """.strip()
            )

            sources.append(
                 SourceReference(
                    document_id=chunk.document_id,
                    filename=chunk.filename,
                    page_number=chunk.page_number,
                    chunk_index=chunk.chunk_index,
                    semantic_rank=chunk.semantic_rank,
                    similarity=chunk.similarity,
                    is_match=chunk.is_match,
                )
                )

        return AssembledContext(
            content="\n\n---\n\n".join(context_parts),
            sources=sources,
            chunk_count=len(sources),
            total_tokens=total_tokens,
        )


