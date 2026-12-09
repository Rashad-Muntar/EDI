
from edi.modules.generation.infrastructure.providers.ollama_provider import (
    OllamaProvider,
)
from edi.modules.generation.application.services.answer_generation_service import (
    AnswerGenerationService,
)
from edi.modules.retrieval.application.services.semantic_search_service import (
    SemanticSearchService,
)
from edi.modules.retrieval.application.services.context_assembly_service import (
    ContextAssemblyService,
)
from edi.infrastructure.database.session import SessionLocal


def main():
    question = (
        "If I accidentally crash my car, "
        "will my insurance cover the repairs?"
    )

    with SessionLocal() as session:

        # 1. Retrieve relevant policy chunks.
        search_service = SemanticSearchService(session)

        chunks = search_service.search(
            question=question,
            limit=5,
        )

        # 2. Assemble the retrieved context.
        assembly_service = ContextAssemblyService()

        assembled_context = assembly_service.assemble(
            chunks=chunks,
            max_tokens=2000,
        )

        # 3. Generate an answer using the local LLM.
        llm_provider = OllamaProvider()

        answer_service = AnswerGenerationService(
            llm_provider=llm_provider,
        )

        result = answer_service.generate_answer(
            question=question,
            context=assembled_context.content,
            sources=assembled_context.sources,
        )

        print("\nQUESTION:")
        print(question)

        print("\nGENERATED ANSWER:")
        print(result.answer)

        print("\nAPPLICATION-CONTROLLED SOURCES:")

        for source in result.sources:
            print(
                f"Page {source.page_number} | "
                f"Chunk {source.chunk_index} | "
                f"{source.filename}"
            )

            
        print("\nPAGE-LEVEL CITATIONS:")

        for citation in result.citations:
            print(
                f"{citation.filename} | "
                f"Page {citation.page_number} | "
                f"Chunks {citation.chunk_indices}"
            )


if __name__ == "__main__":
    main()
