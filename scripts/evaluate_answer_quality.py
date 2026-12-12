
from edi.infrastructure.database.session import SessionLocal

from edi.modules.retrieval.application.services.semantic_search_service import (
    SemanticSearchService,
)
from edi.modules.retrieval.application.services.context_assembly_service import (
    ContextAssemblyService,
)
from edi.modules.knowledge.application.services.answer_generation_service import (
    AnswerGenerationService,
)
from edi.modules.knowledge.infrastructure.providers.ollama_provider import (
    OllamaProvider,
)


TEST_CASES = [
    {
        "question": "If I accidentally crash my car, will my insurance cover the repairs?",
        "expected_concepts": [
            "accidental collision",
            "repair",
            "market value",
            "sum insured",
            "total loss",
            "exclusion",
        ],
    },
    {
        "question": "Will my insurance cover an accident if I was driving without a licence?",
        "expected_concepts": [
            "licence",
            "exclusion",
            "not covered",
        ],
    },
    {
        "question": "What should I do before repairing my damaged vehicle?",
        "expected_concepts": [
            "written consent",
            "inspection",
            "repair",
        ],
    },
]


def main():
    with SessionLocal() as session:

        search_service = SemanticSearchService(session)
        assembly_service = ContextAssemblyService()

        answer_service = AnswerGenerationService(
            llm_provider=OllamaProvider()
        )

        for index, test_case in enumerate(TEST_CASES, start=1):

            question = test_case["question"]

            chunks = search_service.search(
                question=question,
                limit=5,
            )

            assembled = assembly_service.assemble(
                chunks=chunks,
                max_tokens=2000,
            )

            result = answer_service.generate_answer(
                question=question,
                context=assembled.content,
                sources=assembled.sources,
            )

            answer_lower = result.answer.lower()

            matched = [
                concept
                for concept in test_case["expected_concepts"]
                if concept in answer_lower
            ]

            missing = [
                concept
                for concept in test_case["expected_concepts"]
                if concept not in answer_lower
            ]

            print(f"\n{'=' * 60}")
            print(f"TEST CASE {index}")
            print(f"{'=' * 60}")

            print("\nQUESTION:")
            print(question)

            print("\nANSWER:")
            print(result.answer)

            print("\nCONCEPT CHECK:")
            print(f"Matched: {matched}")
            print(f"Missing: {missing}")

            print(
                f"Coverage: {len(matched)}/"
                f"{len(test_case['expected_concepts'])}"
            )


if __name__ == "__main__":
    main()
