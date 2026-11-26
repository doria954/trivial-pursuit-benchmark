"""Crée un échantillon stratifié, traçable et reproductible pour les expériences."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
from pathlib import Path
from typing import Any

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_FILE = PROJECT_ROOT / "data" / "silver" / "answers.parquet"
EXPERIMENTS_DIR = PROJECT_ROOT / "data" / "silver" / "experiments"
STRATA_COLUMNS = ("category", "difficulty", "question_type")
SAMPLE_SIZE = 500
SAMPLE_COLUMNS = [
    "experiment_id",
    "question_id",
    "category",
    "difficulty",
    "question_type",
    "stratum_id",
    "population_count",
    "sample_count",
    "inclusion_probability",
    "sampling_weight",
    "seed",
    "source_sha256",
]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(4 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def load_question_population() -> pd.DataFrame:
    """Extrait une ligne question par identifiant depuis la Silver OBT."""
    obt = pd.read_parquet(SOURCE_FILE)
    required = {"question_id", "category", "difficulty", "type"}
    missing = sorted(required - set(obt.columns))
    if missing:
        raise ValueError("Colonnes absentes de l'OBT Silver : " + ", ".join(missing))
    questions = obt[["question_id", "category", "difficulty", "type"]].drop_duplicates()
    if questions["question_id"].duplicated().any():
        raise ValueError("Les métadonnées d'une question diffèrent entre ses évaluations.")
    return questions.reset_index(drop=True)


def stratum_id(values: tuple[str, str, str]) -> str:
    return json.dumps(values, ensure_ascii=False, separators=(",", ":"))


def allocate_proportionally(
    population: dict[tuple[str, str, str], int], sample_size: int
) -> dict[tuple[str, str, str], int]:
    """Alloue au moins deux tirages par strate non exhaustive, puis au prorata.

    Une strate de population 1 est recensée intégralement. Une strate avec
    plusieurs observations reçoit au moins deux tirages, ce qui permet
    d'estimer sa variance sans bootstrap intra-strate dégénéré.
    """
    total_population = sum(population.values())
    if sample_size < 1 or sample_size > total_population:
        raise ValueError("La taille d'échantillon doit être entre 1 et la population.")

    allocation = {
        key: min(2, count)
        for key, count in sorted(population.items())
    }
    minimum = sum(allocation.values())
    if sample_size < minimum:
        raise ValueError(
            f"Échantillon trop petit: {sample_size} demandé, {minimum} requis "
            "pour tirer au moins deux observations par strate non exhaustive."
        )

    remaining = sample_size - minimum
    while remaining:
        capacity = {key: population[key] - allocation[key] for key in allocation}
        active = {key: n for key, n in capacity.items() if n > 0}
        if not active:
            raise ValueError("La population ne permet pas l'allocation demandée.")

        total_capacity = sum(active.values())
        exact = {key: remaining * n / total_capacity for key, n in active.items()}
        added = {
            key: min(active[key], math.floor(exact[key]))
            for key in active
        }
        placed = sum(added.values())
        for key, count in added.items():
            allocation[key] += count
        remaining -= placed

        if remaining:
            ranked = sorted(
                (key for key in active if allocation[key] < population[key]),
                key=lambda key: (-(exact[key] - math.floor(exact[key])), key),
            )
            if not ranked:
                continue
            for key in ranked:
                if remaining == 0:
                    break
                if allocation[key] < population[key]:
                    allocation[key] += 1
                    remaining -= 1

    return allocation


def build_sample(
    source: pd.DataFrame, experiment_id: str, sample_size: int, seed: int, source_hash: str
) -> tuple[pd.DataFrame, dict[str, Any]]:
    required = {"question_id", "category", "difficulty", "type"}
    missing = sorted(required - set(source.columns))
    if missing:
        raise ValueError("Colonnes Silver manquantes : " + ", ".join(missing))

    frame = source[["question_id", "category", "difficulty", "type"]].copy()
    frame = frame.rename(columns={"type": "question_type"})
    for column in ("question_id", *STRATA_COLUMNS):
        frame[column] = frame[column].astype("string").str.strip()
    if frame[list(("question_id", *STRATA_COLUMNS))].isna().any().any():
        raise ValueError("Les identifiants et les trois champs de strate doivent être remplis.")
    if frame["question_id"].duplicated().any():
        raise ValueError("Le fichier Silver contient des question_id dupliqués.")

    frame = frame.sort_values([*STRATA_COLUMNS, "question_id"], kind="mergesort")
    grouped = {
        tuple(str(key) for key in key_tuple): group
        for key_tuple, group in frame.groupby(list(STRATA_COLUMNS), sort=True, dropna=False)
    }
    population = {key: len(group) for key, group in grouped.items()}
    allocation = allocate_proportionally(population, sample_size)
    rng = random.Random(seed)
    records: list[dict[str, Any]] = []

    for stratum in sorted(grouped):
        group = grouped[stratum]
        count = allocation[stratum]
        selected = rng.sample(group["question_id"].tolist(), count)
        inclusion_probability = count / population[stratum]
        for question_id in selected:
            records.append(
                {
                    "experiment_id": experiment_id,
                    "question_id": question_id,
                    "category": stratum[0],
                    "difficulty": stratum[1],
                    "question_type": stratum[2],
                    "stratum_id": stratum_id(stratum),
                    "population_count": population[stratum],
                    "sample_count": count,
                    "inclusion_probability": inclusion_probability,
                    "sampling_weight": population[stratum] / count,
                    "seed": seed,
                    "source_sha256": source_hash,
                }
            )

    sample = pd.DataFrame(records, columns=SAMPLE_COLUMNS).sort_values(
        ["stratum_id", "question_id"], kind="mergesort"
    ).reset_index(drop=True)
    manifest = {
        "experiment_id": experiment_id,
        "source_file": SOURCE_FILE.relative_to(PROJECT_ROOT).as_posix(),
        "source_sha256": source_hash,
        "population_size": len(frame),
        "sample_size": sample_size,
        "seed": seed,
        "stratification_columns": list(STRATA_COLUMNS),
        "allocation_method": (
            "Allouer un minimum de deux observations par strate ayant une population "
            "d'au moins deux; recenser intégralement les strates de taille un; répartir "
            "le solde au prorata de la capacité restante par méthode des plus forts restes."
        ),
        "uncertainty_method": (
            "Variance stratifiée avec correction de population finie. Les strates de "
            "population un sont recensées et contribuent une variance nulle; les autres "
            "strates ont au moins deux observations. Aucun bootstrap intra-strate singleton."
        ),
        "strata": [
            {
                "stratum_id": stratum_id(key),
                "category": key[0],
                "difficulty": key[1],
                "question_type": key[2],
                "population_count": population[key],
                "sample_count": allocation[key],
                "inclusion_probability": allocation[key] / population[key],
                "sampling_weight": population[key] / allocation[key],
            }
            for key in sorted(population)
        ],
        "sample_question_ids_sha256": hashlib.sha256(
            "\n".join(sample["question_id"].astype(str)).encode("utf-8")
        ).hexdigest(),
    }
    validate_sample(sample, population, sample_size, experiment_id, source_hash)
    return sample, manifest


def validate_sample(
    sample: pd.DataFrame,
    population: dict[tuple[str, str, str], int],
    sample_size: int,
    experiment_id: str,
    source_hash: str,
) -> None:
    if len(sample) != sample_size:
        raise AssertionError(f"Échantillon attendu {sample_size}, obtenu {len(sample)}.")
    if sample["question_id"].duplicated().any():
        raise AssertionError("L'échantillon contient des question_id dupliqués.")
    if set(sample["experiment_id"]) != {experiment_id}:
        raise AssertionError("L'identifiant d'expérience est incohérent.")
    if set(sample["source_sha256"]) != {source_hash}:
        raise AssertionError("L'empreinte source est incohérente.")
    if not math.isclose(
        float(sample["sampling_weight"].sum()),
        float(sum(population.values())),
        rel_tol=0,
        abs_tol=1e-8,
    ):
        raise AssertionError("La somme des poids doit représenter toute la population.")

    for key, group in sample.groupby(list(STRATA_COLUMNS), sort=True):
        stratum = tuple(str(value) for value in key)
        if group["sample_count"].nunique() != 1 or int(group["sample_count"].iloc[0]) != len(group):
            raise AssertionError(f"Effectif d'échantillon incohérent pour {stratum}.")
        if group["population_count"].nunique() != 1 or int(group["population_count"].iloc[0]) != population[stratum]:
            raise AssertionError(f"Effectif de population incohérent pour {stratum}.")

    for row in sample.itertuples(index=False):
        key = (row.category, row.difficulty, row.question_type)
        if row.population_count != population[key]:
            raise AssertionError(f"Effectif de population incorrect pour {key}.")
        if row.sampling_weight != row.population_count / row.sample_count:
            raise AssertionError(f"Poids d'échantillonnage incorrect pour {key}.")
        if not math.isclose(
            row.inclusion_probability,
            row.sample_count / row.population_count,
            rel_tol=0,
            abs_tol=1e-12,
        ):
            raise AssertionError(f"Probabilité d'inclusion incorrecte pour {key}.")
        if row.population_count > 1 and row.sample_count < 2:
            raise AssertionError(f"Une strate non exhaustive a un seul tirage: {key}.")


def write_immutable(path: Path, payload: bytes) -> None:
    if path.exists():
        if path.read_bytes() != payload:
            raise FileExistsError(
                f"{path} existe déjà avec un contenu différent; choisissez un autre experiment_id."
            )
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(payload)
    temporary.replace(path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--seed", required=True, type=int)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", args.experiment_id):
        parser.error("--experiment-id ne doit contenir que lettres, chiffres, point, tiret ou underscore.")
    return args


def main() -> int:
    args = parse_args()
    source = load_question_population()
    source_hash = file_sha256(SOURCE_FILE)
    sample_a, manifest = build_sample(
        source, args.experiment_id, SAMPLE_SIZE, args.seed, source_hash
    )
    sample_b, manifest_b = build_sample(
        source, args.experiment_id, SAMPLE_SIZE, args.seed, source_hash
    )
    if not sample_a.equals(sample_b) or manifest != manifest_b:
        raise AssertionError("La sélection n'est pas reproductible avec la même graine.")

    output_dir = EXPERIMENTS_DIR / args.experiment_id
    sample_path = output_dir / "sample_500.parquet"
    manifest_path = output_dir / "manifest.json"
    parquet_payload = sample_a.to_parquet(index=False, compression="zstd")
    manifest_payload = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    write_immutable(sample_path, parquet_payload)
    write_immutable(manifest_path, manifest_payload)
    print(f"Échantillon reproductible validé : {len(sample_a)} questions.")
    print(f"Strates : {len(manifest['strata'])}; graine : {args.seed}.")
    print(f"Questions : {sample_path.relative_to(PROJECT_ROOT)}")
    print(f"Manifeste : {manifest_path.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
