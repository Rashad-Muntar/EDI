
from edi.modules.generation.infrastructure.providers.ollama_provider import (
    OllamaProvider,
)


def main():
    provider = OllamaProvider()

    prompt = """
You are an insurance policy assistant.

Policy:
Accidental collision damage is covered.
The insurer may repair, replace, reinstate, or pay for the damage.
The maximum payable is the market value or sum insured,
whichever is less.

Question:
If I accidentally crash my car, will my insurance cover the repairs?

Answer using only the policy information provided.
"""

    answer = provider.generate(prompt)

    print("\nMODEL RESPONSE:")
    print(answer)


if __name__ == "__main__":
    main()
