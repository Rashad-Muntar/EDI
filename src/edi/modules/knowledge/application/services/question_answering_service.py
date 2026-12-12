from dataclasses import dataclass

from edi.modules.knowledge.application.services.answer_generation_service import (
    AnswerGenerationService,
)
from edi.modules.knowledge.domain.entities.generated_answer import (
    GeneratedAnswer,
)
from edi.modules.retrieval.application.services.context_assembly_service import (
    ContextAssemblyService,
)
from edi.modules.retrieval.application.services.semantic_search_service import (
    SemanticSearchService,
)


@dataclass(frozen=True)
class QuestionAnswerResult:
    generated_answer: GeneratedAnswer
    retrieved_chunk_count: int
    context_chunk_count: int
    total_context_tokens: int


class QuestionAnsweringService:

    def __init__(
        self,
        semantic_search_service: SemanticSearchService,
        context_assembly_service: ContextAssemblyService,
        answer_generation_service: AnswerGenerationService,
    ):
        self.semantic_search_service = semantic_search_service
        self.context_assembly_service = context_assembly_service
        self.answer_generation_service = answer_generation_service

    def answer_question(
        self,
        question: str,
        retrieval_limit: int = 5,
        max_context_tokens: int = 2000,
    ) -> QuestionAnswerResult:

        if not question.strip():
            raise ValueError("Question cannot be empty.")

        # 1. Retrieve relevant document chunks.
        retrieved_chunks = self.semantic_search_service.search(
            question=question,
            limit=retrieval_limit,
        )

        # 2. Assemble the retrieved chunks into context.
        assembled_context = self.context_assembly_service.assemble(
            chunks=retrieved_chunks,
            max_tokens=max_context_tokens,
        )

        # 3. Generate an answer using the assembled context.
        generated_answer = self.answer_generation_service.generate_answer(
            question=question,
            context=assembled_context.content,
            sources=assembled_context.sources,
        )

        return QuestionAnswerResult(
            generated_answer=generated_answer,
            retrieved_chunk_count=len(retrieved_chunks),
            context_chunk_count=assembled_context.chunk_count,
            total_context_tokens=assembled_context.total_tokens,
        )

