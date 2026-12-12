from pydantic import BaseModel, Field


class AskQuestionRequestSchema(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=2000,
        description="Question to ask about the available documents.",
    )


class CitationResponseSchema(BaseModel):
    filename: str
    page_number: int
    chunk_indices: list[int]


class AskQuestionResponseSchema(BaseModel):
    answer: str
    citations: list[CitationResponseSchema]
    retrieved_chunk_count: int
    context_chunk_count: int
    total_context_tokens: int