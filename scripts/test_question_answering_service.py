from edi.infrastructure.database.session import SessionLocal

from edi.modules.generation.application.services.answer_generation_service import (
    AnswerGenerationService,
)
from edi.modules.knowledge.application.services.question_answering_service import (
    QuestionAnsweringService,
)
from edi.modules.knowledge.infrastructure.providers.ollama_provider import (
    OllamaProvider,
)
from edi.modules.ingestion.infrastructure.embeddings.sentence_transformer_provider import (
    SentenceTransformerProvider,
)
from edi.modules.retrieval.application.services.context_assembly_service import (
    ContextAssemblyService,
)
from edi.modules.retrieval.application.services.semantic_search_service import (
    SemanticSearchService,
)


def main():
    with SessionLocal() as session:
        embedding_provider = SentenceTransformerProvider()
        llm_provider = OllamaProvider()

        semantic_search_service = SemanticSearchService(
            session=session,
            embedding_provider=embedding_provider,
        )

        context_assembly_service = ContextAssemblyService()

        answer_generation_service = AnswerGenerationService(
            llm_provider=llm_provider,
        )

        question_answering_service = QuestionAnsweringService(
            semantic_search_service=semantic_search_service,
            context_assembly_service=context_assembly_service,
            answer_generation_service=answer_generation_service,
        )

        question = "If I accidentally crash my car, will my insurance cover the repairs?"

        result = question_answering_service.answer_question(
            question=question,
            retrieval_limit=5,
            max_context_tokens=2000,
        )

        print("\nQUESTION:")
        print(question)

        print("\nGENERATED ANSWER:")
        print(result.generated_answer.answer)

        print("\nCITATIONS:")
        for citation in result.generated_answer.citations:
            print(
                f"Document: {citation.filename} | "
                f"Page: {citation.page_number} | "
                f"Chunks: {citation.chunk_indices}"
            )

        print("\nEXECUTION METRICS:")
        print(f"Retrieved chunks: {result.retrieved_chunk_count}")
        print(f"Context chunks: {result.context_chunk_count}")
        print(f"Context tokens: {result.total_context_tokens}")


if __name__ == "__main__":
    main()