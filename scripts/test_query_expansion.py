
from edi.modules.retrieval.application.services.query_expansion_service import (
    QueryExpansionService,
)

expander = QueryExpansionService()

questions = [
    "Will my insurance cover an accident if I was driving without a licence?",
    "If I accidentally crash my car, will my insurance cover the repairs?",
    "What should I do before repairing my damaged vehicle?",
]

for question in questions:
    print("\nQuestion:", question)
    print("Expanded terms:", expander.expand(question))
