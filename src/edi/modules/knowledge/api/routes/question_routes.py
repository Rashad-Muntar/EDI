from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from edi.modules.knowledge.api.dependencies import (
    get_question_answering_service,
)
from edi.modules.knowledge.api.schemas.question_schema import (
    AskQuestionRequestSchema,
    AskQuestionResponseSchema,
    CitationResponseSchema,
)
from edi.modules.knowledge.application.services.question_answering_service import (
    QuestionAnsweringService,
)




router = APIRouter(
    prefix="/questions",
    tags=["Knowledge"],
)


@router.post(
    "",
    response_model=AskQuestionResponseSchema,
    status_code=status.HTTP_200_OK,
)
def ask_question(
    request: AskQuestionRequestSchema,
    service: Annotated[
        QuestionAnsweringService,
        Depends(get_question_answering_service),
    ],
):
    try:
        result = service.answer_question(
            question=request.question,
        )

        return AskQuestionResponseSchema(
            answer=result.generated_answer.answer,
            citations=[
                CitationResponseSchema(
                    filename=citation.filename,
                    page_number=citation.page_number,
                    chunk_indices=list(citation.chunk_indices),
                )
                for citation in result.generated_answer.citations
            ],
            retrieved_chunk_count=result.retrieved_chunk_count,
            context_chunk_count=result.context_chunk_count,
            total_context_tokens=result.total_context_tokens,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc