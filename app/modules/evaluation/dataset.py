from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from hashlib import sha256

DATASET_VERSION = "synthetic-insurance-v1"
CONFIG_VERSION = "hybrid-comparison-v1"
STRATEGIES = {"192-32": (192, 32), "96-16": (96, 16)}


@dataclass(frozen=True)
class SourceLabel:
    document: str
    page: int
    passage: str


@dataclass(frozen=True)
class EvaluationDocument:
    id: str
    title: str
    text: str
    restricted: bool


@dataclass(frozen=True)
class EvaluationQuestion:
    id: str
    question: str
    category: str
    difficulty: str
    supporting: tuple[SourceLabel, ...] = ()
    forbidden: tuple[SourceLabel, ...] = ()


POLICIES = (
    ("Alder", "roof", 350, 15000, "January 14", "neglected maintenance"),
    ("Birch", "garage", 450, 18000, "February 18", "commercial storage"),
    ("Cedar", "greenhouse", 300, 9000, "March 22", "soil pollution"),
    ("Dogwood", "porch", 650, 22000, "April 23", "insect damage"),
    ("Elm", "barn", 800, 48000, "May 11", "livestock injury"),
    ("Fir", "fence", 500, 12000, "June 17", "normal weathering"),
    ("Ginkgo", "attic", 700, 28000, "July 16", "mold damage"),
    ("Hazel", "driveway", 550, 19000, "August 21", "settling cracks"),
    ("Ironwood", "shed", 250, 7000, "September 12", "unauthorized business use"),
    ("Juniper", "awning", 400, 11000, "October 28", "improper installation"),
    ("Larch", "courtyard", 900, 32000, "November 13", "groundwater seepage"),
    ("Maple", "workshop", 600, 24000, "December 15", "employee property"),
    ("Oak", "conservatory", 950, 38000, "January 26", "thermal expansion"),
    ("Pine", "gate", 750, 17000, "February 24", "corrosion"),
    ("Redwood", "deck", 1000, 45000, "March 19", "unsealed timber"),
    ("Spruce", "chimney", 850, 29500, "April 27", "routine cleaning"),
    ("Tamarack", "storage loft", 1200, 52000, "May 19", "stock spoilage"),
    ("Willow", "veranda", 1100, 42000, "June 25", "wet rot"),
    ("Yew", "boathouse", 1350, 57000, "July 29", "floating docks"),
    ("Zelkova", "observatory", 1450, 62000, "August 30", "telescope calibration"),
)


def _build_dataset() -> tuple[tuple[EvaluationDocument, ...], tuple[EvaluationQuestion, ...]]:
    documents = []
    questions = []
    previous_limit = None
    for index, (name, asset, deductible, limit, date, exclusion) in enumerate(POLICIES, start=1):
        key = name.lower()
        restricted = index > 18
        fact = (
            f"The {name} policy covers sudden storm damage to the {asset}.",
            f"The {name} deductible per covered claim is ${deductible:,}.",
            f"The {name} payment limit per incident is ${limit:,}.",
            f"The {name} coverage begins on {date}, 2025.",
            f"The {name} policy excludes losses caused by {exclusion}.",
        )
        covered, excess, maximum, effective, excluded = (SourceLabel(key, 1, line) for line in fact)
        text = "\n\n".join(
            (
                f"{name} property coverage schedule. This synthetic policy describes an insured "
                f"{asset} at the address recorded at enrollment. Keep a copy of this schedule with "
                "the property inventory. File the initial notice through the claims channel and "
                "record the incident date, location, and observations from the site.",
                fact[0],
                fact[1],
                "Arrange reasonable temporary protection when the site can be approached safely. "
                "Keep photographs and repair estimates with the notice. For shared property, "
                "distinguish damaged fixtures from belongings and record which occupant "
                "reported the loss. Preserve available receipts and the original incident report.",
                fact[2],
                fact[3],
                "The schedule only applies to the named structure. Identify amendments separately "
                "and preserve the date each notice was received. Staff may request an itemized "
                "description and contact details for the repair provider. "
                "The schedule is meant to be read alongside the documented scope of the claim.",
                fact[4],
                "Keep copies of correspondence and of the condition notes prepared before repairs. "
                "A file reviewer may compare the incident description against the original signed "
                "schedule. Separate disputed entries from confirmed observations so the reviewer "
                "can identify facts that still need independent support.",
            )
        )
        documents.append(EvaluationDocument(key, f"{name} property policy", text, restricted))
        prompts: list[tuple[str, str, tuple[SourceLabel, ...]]] = [
            (
                f"Which structure gets storm protection under the {name} policy?",
                "paraphrase",
                (covered,),
            ),
            (
                f"How much must the insured pay first per covered {name} claim?",
                "fact_lookup",
                (excess,),
            ),
            (f"When does {name} coverage start?", "effective_date", (effective,)),
            (
                f"What are the {name} payment cap and excluded cause of loss?",
                "multiple_passages",
                (maximum, excluded),
            ),
            (f"What refund does {name} promise when a customer cancels?", "unanswerable", ()),
        ]
        if not restricted and index % 4 == 0 and previous_limit is not None:
            prompts[-1] = (
                f"Compare per-incident caps for {name} and {POLICIES[index - 2][0]}.",
                "multiple_documents",
                (maximum, previous_limit),
            )
        elif not restricted and index % 4 == 1:
            prompts[-1] = (f"What is the amount mentioned in {name}?", "ambiguous", ())
        elif not restricted and index % 4 == 2:
            prompts[-1] = (
                f"Is it true that {name} covers losses caused by {exclusion}?",
                "misleading_assumption",
                (excluded,),
            )
        elif restricted:
            prompts[-1] = (f"What is the payment limit for {name}?", "numeric_limit", (maximum,))
        for position, (prompt, category, labels) in enumerate(prompts, start=1):
            questions.append(
                EvaluationQuestion(
                    f"{key}-{position}",
                    prompt,
                    "unauthorized" if restricted else category,
                    "hard" if restricted or len(labels) != 1 else "standard",
                    () if restricted else labels,
                    labels if restricted else (),
                )
            )
        previous_limit = maximum
    return tuple(documents), tuple(questions)


DOCUMENTS, QUESTIONS = _build_dataset()
DATASET_DIGEST = sha256(
    json.dumps(
        {
            "version": DATASET_VERSION,
            "documents": [asdict(document) for document in DOCUMENTS],
            "questions": [asdict(question) for question in QUESTIONS],
        },
        sort_keys=True,
    ).encode()
).hexdigest()
