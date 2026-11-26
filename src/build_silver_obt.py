"""Construit la table Silver dénormalisée des questions et évaluations."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow.parquet as pq

from clean_questions import (
    SOURCE_COLUMNS as QUESTION_SOURCE_COLUMNS,
    clean_text,
    parse_incorrect_answers,
    question_signature,
)


ROOT = Path(__file__).resolve().parents[1]
QUESTIONS_CSV = ROOT / "data/bronze/questions_raw.csv"
ANSWERS_CSV = ROOT / "data/bronze/answers.csv"
OUTPUT = ROOT / "data/silver/answers.parquet"
QUESTION_COLUMNS = [*QUESTION_SOURCE_COLUMNS, "question_id"]
QUESTION_BOOLEAN_FIELDS = {
    "ai_correct",
    "format_valid",
    "letter_valid",
    "eligible_for_confirmatory_analysis",
}
INTEGER_FIELDS = {
    "completion_tokens",
    "reasoning_tokens",
    "prompt_tokens",
    "total_tokens",
    "rate_limit_retries",
}
FLOAT_FIELDS = {
    "response_time",
    "sampling_weight",
    "rate_limit_wait_seconds",
}
TIMESTAMP_FIELDS = {"evaluated_at"}
def build_questions() -> pd.DataFrame:
    raw = pd.read_csv(QUESTIONS_CSV, dtype=str, keep_default_na=False, encoding="utf-8")
    missing = set(QUESTION_SOURCE_COLUMNS) - set(raw.columns)
    if missing:
        raise ValueError(f"Colonnes questions absentes : {sorted(missing)}")

    cleaned: list[dict[str, Any]] = []
    anomalies: list[str] = []
    for line_number, row in enumerate(raw.to_dict(orient="records"), start=2):
        cleaned.append(
            {
                "category": clean_text(row["category"]).casefold(),
                "type": clean_text(row["type"]).casefold(),
                "difficulty": clean_text(row["difficulty"]).casefold(),
                "question": clean_text(row["question"]),
                "correct_answer": clean_text(row["correct_answer"]),
                "incorrect_answers": parse_incorrect_answers(
                    row["incorrect_answers"], line_number, anomalies
                ),
            }
        )

    questions = pd.DataFrame(cleaned, columns=QUESTION_SOURCE_COLUMNS)
    signatures = questions.apply(
        lambda row: question_signature(row.to_dict()), axis=1
    )
    occurrences: Counter[str] = Counter()
    question_ids: list[str] = []
    for signature in signatures:
        occurrence = occurrences[signature]
        occurrences[signature] += 1
        stable_value = f"{signature}\noccurrence={occurrence}"
        question_ids.append(hashlib.sha256(stable_value.encode("utf-8")).hexdigest())
    questions["question_id"] = question_ids
    if anomalies:
        print(f"Anomalies de nettoyage des questions : {len(anomalies)}")
        for anomaly in anomalies[:10]:
            print(f"- {anomaly}")
    return questions[QUESTION_COLUMNS]


def type_answers(answers: pd.DataFrame) -> pd.DataFrame:
    for column in answers.columns:
        if column == "question_id":
            continue
        if column in QUESTION_BOOLEAN_FIELDS:
            mapped = answers[column].map({"true": True, "false": False, "": pd.NA})
            invalid = answers[column].ne("") & mapped.isna()
            if invalid.any():
                raise ValueError(f"Valeurs booléennes invalides dans {column}")
            answers[column] = mapped.astype("boolean")
        elif column in INTEGER_FIELDS:
            answers[column] = pd.to_numeric(
                answers[column].replace("", pd.NA), errors="raise"
            ).astype("Int64")
        elif column in FLOAT_FIELDS:
            answers[column] = pd.to_numeric(
                answers[column].replace("", pd.NA), errors="raise"
            ).astype("Float64")
        elif column in TIMESTAMP_FIELDS:
            answers[column] = pd.to_datetime(
                answers[column].replace("", pd.NA), errors="raise", utc=True
            )
        else:
            answers[column] = answers[column].astype("string").replace("", pd.NA)
    return answers


def validate_and_merge() -> pd.DataFrame:
    if not QUESTIONS_CSV.is_file() or not ANSWERS_CSV.is_file():
        raise FileNotFoundError("Les deux CSV Bronze questions_raw.csv et answers.csv sont requis.")

    questions = build_questions()
    answers = pd.read_csv(ANSWERS_CSV, dtype=str, keep_default_na=False, encoding="utf-8")
    required = {"question_id", "evaluation_scope", "experiment_id", "model_name", "prompt_id", "prompt_version", "ai_correct"}
    missing = required - set(answers.columns)
    if missing:
        raise ValueError(f"Colonnes answers.csv absentes : {sorted(missing)}")
    if len(questions) != 5299 or questions["question_id"].nunique() != 5299:
        raise ValueError("questions_raw.csv ne produit pas exactement 5 299 identifiants uniques.")
    if len(answers) != 12598:
        raise ValueError(f"answers.csv contient {len(answers)} lignes au lieu de 12 598.")

    unknown_ids = set(answers["question_id"]) - set(questions["question_id"])
    if unknown_ids:
        raise ValueError(f"{len(unknown_ids)} identifiants de answers.csv sont absents des questions.")

    expected_counts = {
        "gemma3:1b": (5299, 2207),
        "Gemma-4-12b": (7299, 3771 + 0),
    }
    for model, (expected_rows, _) in expected_counts.items():
        actual_rows = int(answers["model_name"].eq(model).sum())
        if actual_rows != expected_rows:
            raise ValueError(f"{model}: {actual_rows} lignes au lieu de {expected_rows}.")

    primary = answers["evaluation_scope"].eq("benchmark_principal")
    local_correct = int(answers.loc[primary & answers["model_name"].eq("gemma3:1b"), "ai_correct"].eq("true").sum())
    remote_correct = int(answers.loc[primary & answers["model_name"].eq("Gemma-4-12b"), "ai_correct"].eq("true").sum())
    if (local_correct, remote_correct) != (2207, 3771):
        raise ValueError(f"Scores principaux inattendus : Gemma 3={local_correct}, Gemma 4={remote_correct}.")

    if int(answers["evaluation_scope"].eq("experimentation").sum()) != 2000:
        raise ValueError("Le nombre d'évaluations expérimentales n'est pas 2 000.")
    expected_sources = {
        "data/silver/ai_responses.parquet": 5299,
        "data/silver/remote_responses/Gemma-4-12b-31aacc5a_letter_choice_v1.parquet": 5299,
        **{
            f"data/silver/experiments/prompt-study-500-v1/results/Gemma-4-12b/{prompt}-v1.parquet": 500
            for prompt in ("letter_choice_v1", "few_shot_v1", "expert_v1", "structured_json_v1")
        },
    }
    if answers["source_file"].value_counts().to_dict() != expected_sources:
        raise ValueError("Les six effectifs attendus par source Bronze ne sont pas présents.")
    keys = ["evaluation_scope", "experiment_id", "question_id", "model_name", "prompt_id", "prompt_version"]
    if answers.duplicated(keys).any():
        raise ValueError("answers.csv contient un doublon à la granularité d'évaluation.")

    answers = type_answers(answers)
    merged = answers.merge(
        questions,
        on="question_id",
        how="left",
        validate="many_to_one",
        indicator="_question_match",
        sort=False,
    )
    if not merged["_question_match"].eq("both").all():
        raise ValueError("Une évaluation n'a pas trouvé sa question Bronze.")
    merged = merged.drop(columns="_question_match")
    experiment_rows = merged[merged["evaluation_scope"].eq("experimentation")]
    for field in ("sampling_weight", "choice_order", "generation_parameters"):
        if experiment_rows[field].isna().any():
            raise ValueError(f"Une métadonnée expérimentale {field} est manquante.")
    return merged


def write_parquet_atomic(frame: pd.DataFrame, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(
        prefix=f".{output.name}.", suffix=".tmp", dir=output.parent
    )
    os.close(descriptor)
    try:
        frame.to_parquet(temp_name, engine="pyarrow", compression="zstd", index=False)
        with open(temp_name, "rb") as stream:
            os.fsync(stream.fileno())
        parquet = pq.ParquetFile(temp_name)
        if parquet.metadata.num_rows != len(frame):
            raise ValueError("Le nombre de lignes a changé pendant la sérialisation Parquet.")
        if any(parquet.metadata.row_group(i).column(j).compression != "ZSTD"
               for i in range(parquet.metadata.num_row_groups)
               for j in range(parquet.metadata.row_group(i).num_columns)):
            raise ValueError("Le fichier Parquet n'est pas entièrement compressé en ZSTD.")
        restored = pd.read_parquet(temp_name, engine="pyarrow")
        if not restored.columns.equals(frame.columns) or len(restored) != len(frame):
            raise ValueError("Le schéma ou l'effectif a changé pendant la sérialisation Parquet.")
        pd.testing.assert_frame_equal(frame, restored, check_dtype=False, check_like=False)
        os.replace(temp_name, output)
    except Exception:
        Path(temp_name).unlink(missing_ok=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    output = args.output.resolve()

    obt = validate_and_merge()
    write_parquet_atomic(obt, output)
    print(f"OBT construite : {output}")
    print(f"Questions distinctes : {obt['question_id'].nunique():,}")
    print(f"Évaluations : {len(obt):,}")
    print(f"Colonnes : {len(obt.columns)}")
    print(f"Compression : ZSTD")
    print(f"Gemma 3 : {int(obt.loc[obt['evaluation_scope'].eq('benchmark_principal') & obt['model_name'].eq('gemma3:1b'), 'ai_correct'].sum())}/5 299")
    print(f"Gemma 4 principal : {int(obt.loc[obt['evaluation_scope'].eq('benchmark_principal') & obt['model_name'].eq('Gemma-4-12b'), 'ai_correct'].sum())}/5 299")
    print(f"Expérimentations : {int(obt['evaluation_scope'].eq('experimentation').sum()):,}")


if __name__ == "__main__":
    main()
