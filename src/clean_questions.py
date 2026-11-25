"""Nettoie les questions Bronze et les écrit en Parquet dans la couche Silver."""

from __future__ import annotations

import hashlib
import html
import json
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[1]
BRONZE_FILE = BASE_DIR / "data" / "bronze" / "questions_raw.csv"
SILVER_FILE = BASE_DIR / "data" / "silver" / "questions_clean.parquet"

SOURCE_COLUMNS = [
    "category",
    "type",
    "difficulty",
    "question",
    "correct_answer",
    "incorrect_answers",
]
OUTPUT_COLUMNS = [*SOURCE_COLUMNS, "question_id"]
VALID_TYPES = {"multiple", "boolean"}
VALID_DIFFICULTIES = {"easy", "medium", "hard"}


def clean_text(value: Any) -> str:
    """Décode les entités HTML, normalise Unicode et réduit les espaces."""
    if value is None or pd.isna(value):
        return ""
    decoded = html.unescape(str(value))
    normalized = unicodedata.normalize("NFC", decoded)
    return " ".join(normalized.split())


def parse_incorrect_answers(value: Any, row_number: int, anomalies: list[str]) -> list[str] | None:
    """Convertit le JSON Bronze en liste de textes sans perdre une valeur invalide."""
    # Ne pas décoder les entités HTML avant json.loads : un &quot; contenu dans
    # une réponse deviendrait un guillemet non échappé et casserait le JSON.
    raw = " ".join(str(value).split()) if value is not None else ""
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        anomalies.append(f"ligne {row_number}: incorrect_answers n'est pas un JSON valide")
        # Conserver la valeur d'origine dans une liste pour ne pas supprimer la ligne.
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
    """Sérialisation canonique utilisée pour détecter les doublons et créer les IDs."""
    payload = {column: row[column] for column in SOURCE_COLUMNS}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def human_size(size_bytes: int) -> str:
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:,.1f} {unit}"
        size /= 1024
    return f"{size_bytes:,} B"


def print_counts(title: str, values: pd.Series) -> None:
    print(f"{title} :")
    if values.empty:
        print("  (aucune valeur)")
        return
    for label, count in values.items():
        print(f"  {label}: {count}")


def main() -> None:
    if not BRONZE_FILE.exists():
        raise FileNotFoundError(f"Fichier Bronze introuvable : {BRONZE_FILE}")

    bronze_size = BRONZE_FILE.stat().st_size
    source = pd.read_csv(BRONZE_FILE, dtype=str, keep_default_na=False, encoding="utf-8")
    missing_columns = [column for column in SOURCE_COLUMNS if column not in source.columns]
    if missing_columns:
        raise ValueError(f"Colonnes Bronze manquantes : {', '.join(missing_columns)}")

    anomalies: list[str] = []
    cleaned_rows: list[dict[str, Any]] = []

    for row_number, raw in enumerate(source.to_dict(orient="records"), start=2):
        category = clean_text(raw["category"]).casefold()
        question_type = clean_text(raw["type"]).casefold()
        difficulty = clean_text(raw["difficulty"]).casefold()

        row = {
            "category": category,
            "type": question_type,
            "difficulty": difficulty,
            "question": clean_text(raw["question"]),
            "correct_answer": clean_text(raw["correct_answer"]),
            "incorrect_answers": parse_incorrect_answers(
                raw["incorrect_answers"], row_number, anomalies
            ),
        }
        cleaned_rows.append(row)

    clean = pd.DataFrame(cleaned_rows, columns=SOURCE_COLUMNS)

    # Signaler les champs vides et les valeurs hors des référentiels attendus.
    for column in SOURCE_COLUMNS:
        if column == "incorrect_answers":
            missing_count = int(clean[column].isna().sum())
        else:
            missing_count = int(clean[column].map(lambda value: value == "").sum())
        if missing_count:
            anomalies.append(f"{missing_count} valeur(s) manquante(s) dans {column}")

    invalid_types = sorted(set(clean["type"]) - VALID_TYPES - {""})
    invalid_difficulties = sorted(set(clean["difficulty"]) - VALID_DIFFICULTIES - {""})
    if invalid_types:
        anomalies.append(f"types de questions inattendus : {invalid_types}")
    if invalid_difficulties:
        anomalies.append(f"niveaux de difficulté inattendus : {invalid_difficulties}")

    signatures = clean.apply(
        lambda row: question_signature(row.to_dict()), axis=1
    )
    duplicate_rows = int(signatures.duplicated(keep="first").sum())
    if duplicate_rows:
        anomalies.append(f"{duplicate_rows} ligne(s) dupliquée(s) après normalisation; conservées")

    # L'occurrence dans l'ordre source distingue les lignes identiques tout en
    # gardant des identifiants déterministes pour un même fichier d'entrée.
    occurrence_by_signature: Counter[str] = Counter()
    question_ids: list[str] = []
    for signature in signatures:
        occurrence = occurrence_by_signature[signature]
        occurrence_by_signature[signature] += 1
        stable_value = f"{signature}\noccurrence={occurrence}"
        question_ids.append(hashlib.sha256(stable_value.encode("utf-8")).hexdigest())
    clean["question_id"] = question_ids
    clean = clean[OUTPUT_COLUMNS]

    SILVER_FILE.parent.mkdir(parents=True, exist_ok=True)
    clean.to_parquet(SILVER_FILE, engine="pyarrow", compression="zstd", index=False)
    silver_size = SILVER_FILE.stat().st_size

    # Résumé avant/après et anomalies : aucune ligne n'est supprimée.
    print("Résumé de la transformation Bronze → Silver")
    print(f"Questions lues : {len(source):,}")
    print(f"Questions écrites : {len(clean):,}")
    print(f"Fichier Bronze : {human_size(bronze_size)} ({BRONZE_FILE})")
    print(f"Fichier Silver : {human_size(silver_size)} ({SILVER_FILE})")
    print_counts("Catégories", clean["category"].value_counts(dropna=False).sort_index())
    print_counts("Difficultés", clean["difficulty"].value_counts(dropna=False).sort_index())
    print_counts("Types de questions", clean["type"].value_counts(dropna=False).sort_index())

    if anomalies:
        print(f"Anomalies signalées ({len(anomalies)}) :")
        for anomaly in anomalies:
            print(f"- {anomaly}")
    else:
        print("Anomalies : aucune valeur manquante, aucun doublon ni valeur de type/difficulté inattendue.")
    print("Aucune ligne n'a été supprimée.")


if __name__ == "__main__":
    main()
