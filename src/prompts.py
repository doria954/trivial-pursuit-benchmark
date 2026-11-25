"""Formulations centralisées des prompts d'évaluation."""

from __future__ import annotations

from collections.abc import Sequence
import json
import re


LETTER_CHOICE_V1 = "letter_choice_v1"
FEW_SHOT_V1 = "few_shot_v1"
EXPERT_V1 = "expert_v1"
STRUCTURED_JSON_V1 = "structured_json_v1"

HISTORICAL_PROMPT_IDS = (LETTER_CHOICE_V1,)
EXPERIMENT_PROMPT_IDS = (
    LETTER_CHOICE_V1,
    FEW_SHOT_V1,
    EXPERT_V1,
    STRUCTURED_JSON_V1,
)
PROMPT_IDS = EXPERIMENT_PROMPT_IDS
PROMPT_VERSIONS = {prompt_id: "1" for prompt_id in EXPERIMENT_PROMPT_IDS}

_LETTER = re.compile(r"^[A-Z]$")

_FEW_SHOT_EXAMPLES = """Examples (these are invented examples, not evaluation questions):

Example 1
In this invented code, `nuv` means `copper`. What does `nuv` mean?
A) silver
B) copper
C) gold
D) iron
Answer: B

Example 2
In this invented code, `vek` means `triangle`. What does `vek` mean?
A) circle
B) square
C) triangle
D) star
Answer: C"""


def build_prompt(
    prompt_id: str,
    question: str,
    question_type: str,
    choices: Sequence[tuple[str, str]],
) -> str:
    """Construit un prompt anglais sans transmettre la réponse attendue."""
    if prompt_id not in EXPERIMENT_PROMPT_IDS:
        raise ValueError(f"Identifiant de prompt inconnu : {prompt_id}")

    options = "\n".join(f"{letter}) {answer}" for letter, answer in choices)
    allowed_letters = ", ".join(letter for letter, _ in choices)

    if question_type == "boolean":
        instruction = (
            "Answer this true-or-false question by choosing one of the listed options. "
            f"Reply with only its letter ({allowed_letters}). Do not explain."
        )
    else:
        instruction = (
            "Answer this multiple-choice question by choosing the correct option. "
            f"Reply with only its letter ({allowed_letters}). Do not explain."
        )

    question_block = f"Question: {question}\n\nOptions:\n{options}"

    if prompt_id == LETTER_CHOICE_V1:
        # Garder exactement le texte historique du prompt zero-shot.
        return f"{instruction}\n\n{question_block}"
    if prompt_id == FEW_SHOT_V1:
        return (
            f"{instruction}\n\n{_FEW_SHOT_EXAMPLES}\n\n"
            f"Now answer the following evaluation question.\n\n{question_block}"
        )
    if prompt_id == EXPERT_V1:
        expert_instruction = (
            "Act as a careful subject-matter expert. Check the options against "
            "your knowledge before choosing. Do not explain your reasoning. "
            f"Reply with only one listed letter ({allowed_letters})."
        )
        return f"{expert_instruction}\n\n{question_block}"
    if prompt_id == STRUCTURED_JSON_V1:
        json_instruction = (
            "Choose the correct listed option. Return exactly one JSON object "
            'with the single key "answer" and a one-letter string value, '
            'for example {"answer":"A"}. Do not include Markdown or extra text.'
        )
        return f"{json_instruction}\n\n{question_block}"
    raise ValueError(f"Identifiant de prompt inconnu : {prompt_id}")


def interpret_response(
    prompt_id: str, raw_response: str, allowed_letters: Sequence[str]
) -> tuple[bool, bool, str | None]:
    """Renvoie (format_valide, lettre_autorisee, lettre_interpretee)."""
    allowed = {str(letter).upper() for letter in allowed_letters}

    if prompt_id == STRUCTURED_JSON_V1:
        try:
            decoded = json.loads(raw_response)
        except (json.JSONDecodeError, TypeError):
            return False, False, None
        if (
            not isinstance(decoded, dict)
            or set(decoded) != {"answer"}
            or not isinstance(decoded["answer"], str)
            or not _LETTER.fullmatch(decoded["answer"])
        ):
            return False, False, None
        letter = decoded["answer"]
    else:
        letter = raw_response.strip().upper()
        if not _LETTER.fullmatch(letter):
            return False, False, None

    is_valid_letter = letter in allowed
    return True, is_valid_letter, letter
