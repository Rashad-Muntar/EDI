
import re


class QueryExpansionService:
    """
    Expands insurance-related terms into alternative expressions
    commonly used in insurance policy documents.
    """

    SYNONYMS = {
        "licence": ["license", "licensed", "unlicensed"],
        "license": ["licence", "licensed", "unlicensed"],
        "crash": ["accident", "collision", "overturning"],
        "accident": ["crash", "collision", "overturning"],
        "repair": ["repairs", "repairing", "reinstatement"],
        "stolen": ["theft", "stealing"],
        "theft": ["stolen", "stealing"],
        "cover": ["coverage", "insured", "indemnity"],
        "coverage": ["cover", "insured", "indemnity"],
        "damage": ["damaged", "loss"],
        "damaged": ["damage", "loss"],
        "consent": ["permission", "authorization"],
        "permission": ["consent", "authorization"],
    }

    STOP_WORDS = {
        "a", "an", "the", "is", "are", "was", "were",
        "will", "would", "can", "could", "should",
        "my", "your", "our", "their", "i", "we",
        "if", "what", "how", "when", "where", "why",
        "do", "does", "did", "have", "has", "had",
        "to", "for", "of", "in", "on", "at", "by",
        "with", "without", "before", "after", "and",
        "or", "but", "me", "you", "it", "this",
        "that", "be", "been", "being",
    }

    def expand(self, query: str) -> list[str]:
        if not query.strip():
            return []

        original_terms = re.findall(
            r"[a-zA-Z0-9]+",
            query.lower(),
        )

        expanded_terms = []

        for term in original_terms:
            if term in self.STOP_WORDS:
                continue

            if term not in expanded_terms:
                expanded_terms.append(term)

            for synonym in self.SYNONYMS.get(term, []):
                if synonym not in expanded_terms:
                    expanded_terms.append(synonym)

        return expanded_terms
