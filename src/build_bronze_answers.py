"""Reconstruit le CSV Bronze des évaluations depuis les Parquet Silver conservés."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT_DIR = Path(
    "data/silver/experiments/prompt-study-500-v1/results/Gemma-4-12b"
)
SOURCES = [
    (Path("data/silver/ai_responses.parquet"), "benchmark_principal", "Ollama"),
    (
        Path(
            "data/silver/remote_responses/"
            "Gemma-4-12b-31aacc5a_letter_choice_v1.parquet"
        ),
        "benchmark_principal",
        "Proxy OpenAI-compatible / serveur d'inférence distant",
    ),
    *[
        (
            EXPERIMENT_DIR / filename,
            "experimentation",
            "Proxy OpenAI-compatible / serveur d'inférence distant",
        )
        for filename in (
            "letter_choice_v1-v1.parquet",
            "few_shot_v1-v1.parquet",
            "expert_v1-v1.parquet",
            "structured_json_v1-v1.parquet",
        )
    ],
]
OUTPUT = Path("data/bronze/answers.csv")
HISTORICAL_SILVER = Path(
    os.environ.get(
        "OBT_HISTORICAL_SILVER_DIR",
        str(
            Path.home()
            / "backups/trivial-pursuit-benchmark/data/archive/pre-obt-20261126/silver"
        ),
    )
)
EXPECTED_SOURCE_ROWS = (5299, 5299, 500, 500, 500, 500)
KEY_COLUMNS = (
    "evaluation_scope",
    "experiment_id",
    "question_id",
    "model_name",
    "prompt_id",
    "prompt_version",
)
ADDED_COLUMNS = (
    "evaluation_scope",
    "inference_provider",
    "source_file",
    "response_raw",
)


def serialize(value: Any) -> str:
    """Convertit une valeur Arrow en cellule CSV explicite et reproductible."""
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and not math.isfinite(value):
        return ""
    return str(value)


def resolve_source(relative_path: Path) -> Path:
    """Lit la source courante ou son archive après la migration OBT."""
    active = ROOT / relative_path
    if active.is_file():
        return active
    silver_relative = relative_path.relative_to("data/silver")
    archived = HISTORICAL_SILVER / silver_relative
    if archived.is_file():
        return archived
    return active


def load_sources() -> tuple[list[dict[str, Any]], list[str], Counter[str]]:
    rows: list[dict[str, Any]] = []
    source_columns: list[str] = []
    counts: Counter[str] = Counter()

    for (relative_path, scope, provider), expected_count in zip(
        SOURCES, EXPECTED_SOURCE_ROWS, strict=True
    ):
        path = resolve_source(relative_path)
        if not path.is_file():
            raise FileNotFoundError(f"Source attendue absente : {relative_path}")

        table = pq.read_table(path)
        if table.num_rows != expected_count:
            raise ValueError(
                f"{relative_path}: {table.num_rows} lignes, "
                f"{expected_count} attendues"
            )
        missing_key_columns = {"question_id", "model_name", "prompt_id"} - set(
            table.column_names
        )
        if missing_key_columns:
            raise ValueError(
                f"{relative_path}: colonnes de clé absentes : "
                f"{sorted(missing_key_columns)}"
            )

        for column in table.column_names:
            if column not in source_columns:
                source_columns.append(column)
        for original in table.to_pylist():
            row = dict(original)
            row["evaluation_scope"] = scope
            row["inference_provider"] = provider
            row["source_file"] = relative_path.as_posix()
            # L'ancien schéma appelait la réponse effectivement conservée ai_answer.
            row["response_raw"] = original.get("raw_response")
            if row["response_raw"] is None:
                row["response_raw"] = original.get("ai_answer")
            rows.append(row)
            counts[relative_path.as_posix()] += 1

    columns = [*ADDED_COLUMNS, *source_columns]
    return rows, columns, counts


def validate(rows: list[dict[str, Any]], counts: Counter[str]) -> None:
    expected = dict(zip((path.as_posix() for path, _, _ in SOURCES), EXPECTED_SOURCE_ROWS, strict=True))
    if dict(counts) != expected:
        raise ValueError(f"Effectifs par source inattendus : {dict(counts)}")
    if len(rows) != 12_598:
        raise ValueError(f"Effectif total inattendu : {len(rows)}")

    keys = [tuple(row.get(column) for column in KEY_COLUMNS) for row in rows]
    duplicates = [key for key, count in Counter(keys).items() if count > 1]
    if duplicates:
        raise ValueError(f"Doublons à la granularité d'évaluation : {duplicates[:3]}")

    primary = sum(row["evaluation_scope"] == "benchmark_principal" for row in rows)
    experimental = sum(row["evaluation_scope"] == "experimentation" for row in rows)
    if (primary, experimental) != (10_598, 2_000):
        raise ValueError(
            f"Périmètres inattendus : {primary} principaux, {experimental} expérimentaux"
        )


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=columns,
                extrasaction="raise",
                lineterminator="\n",
                quoting=csv.QUOTE_MINIMAL,
            )
            writer.writeheader()
            for row in rows:
                writer.writerow({column: serialize(row.get(column)) for column in columns})
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    except Exception:
        Path(temporary_name).unlink(missing_ok=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reconstruit data/bronze/answers.csv depuis les six Parquet définis."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / OUTPUT,
        help="Chemin du CSV produit (par défaut : data/bronze/answers.csv).",
    )
    args = parser.parse_args()

    rows, columns, counts = load_sources()
    validate(rows, counts)
    write_csv(args.output.resolve(), rows, columns)
    print(f"CSV créé : {args.output.resolve()}")
    print(f"Colonnes : {len(columns)}")
    for source, count in counts.items():
        print(f"{source}: {count}")
    print(f"Total : {len(rows)} (10 598 benchmarks principaux, 2 000 expérimentations)")
    print("Validation : effectifs attendus et clé logique sans doublon.")


if __name__ == "__main__":
    main()
