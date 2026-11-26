"""Fonctions communes de nettoyage des questions OpenTDB."""

from __future__ import annotations

import hashlib
import html
import json
import unicodedata
from pathlib import Path
from typing import Any

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[1]
BRONZE_FILE = BASE_DIR / "data" / "bronze" / "questions_raw.csv"
ANSWERS_FILE = BASE_DIR / "data" / "bronze" / "answers.csv"
SILVER_FILE = BASE_DIR / "data" / "silver" / "answers.parquet"
SOURCE_COLUMNS = [
    "category",
    "type",
    "difficulty",
    "question",
    "correct_answer",
    "incorrect_answers",
]
VALID_TYPES = {"multiple", "boolean"}
VALID_DIFFICULTIES = {"easy", "medium", "hard"}


def clean_text(value: Any) -> str:
    """Décode les entités HTML, normalise Unicode et réduit les espaces."""
    if value is None or pd.isna(value):
        return ""
    decoded = html.unescape(str(value))
    normalized = unicodedata.normalize("NFC", decoded)
    return " ".join(normalized.split())


def parse_incorrect_answers(
    value: Any, row_number: int, anomalies: list[str]
) -> list[str] | None:
    """Convertit le JSON Bronze en liste en conservant les valeurs imparfaites."""
    raw = " ".join(str(value).split()) if value is not None else ""
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        anomalies.append(f"ligne {row_number}: incorrect_answers n'est pas un JSON valide")
        return [clean_text(raw)]

    if not isinstance(parsed, list):
        anomalies.append(f"ligne {row_number}: incorrect_answers n'est pas une liste JSON")
        return [clean_text(raw)]

    answers: list[str] = []
    for item_number, item in enumerate(parsed, start=1):
        if not isinstance(item, str):
            anomalies.append(
                f"ligne {row_number}: réponse incorrecte n°{item_number} non textuelle"
            )
        answers.append(clean_text(item))
    return answers


def question_signature(row: dict[str, Any]) -> str:
    """Sérialisation canonique utilisée pour les identifiants question stables."""
    payload = {column: row[column] for column in SOURCE_COLUMNS}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def main() -> None:
    """Compatibilité avec l'ancienne commande de nettoyage question seule."""
    from build_silver_obt import main as build_silver_obt

    build_silver_obt()


if __name__ == "__main__":
    main()
