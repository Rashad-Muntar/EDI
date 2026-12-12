
from edi.infrastructure.database.session import SessionLocal

from edi.modules.retrieval.application.services.semantic_search_service import (
    SemanticSearchService,
)
from edi.modules.retrieval.application.services.context_assembly_service import (
    ContextAssemblyService,
)


def main():
    question = (
        "If I accidentally crash my car, "
        "will my insurance cover the repairs?"
    )

    with SessionLocal() as session:
        search_service = SemanticSearchService(session)

        chunks = search_service.search(
            question=question,
            limit=5,
        )

        assembly_service = ContextAssemblyService()
        assembled = assembly_service.assemble(chunks=chunks, max_tokens=2000)

        print("\nQUESTION:")
        print(question)

        print("\nASSEMBLED CONTEXT:")
        print(assembled.content)

        print("\nCONTEXT METADATA:")
        print(f"Chunks: {assembled.chunk_count}")
        print(f"Total tokens: {assembled.total_tokens}")

        print("\nSOURCE REFERENCES:")
        for source in assembled.sources:
            print(source)


if __name__ == "__main__":
    main()
