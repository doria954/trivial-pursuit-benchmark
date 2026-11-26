"""Exécute une stratégie expérimentale sur l'échantillon figé, distant Gemma seulement."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import fcntl
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

import benchmark as benchmark_api
from prompts import (
    EXPERIMENT_PROMPT_IDS,
    LETTER_CHOICE_V1,
    PROMPT_VERSIONS,
    build_prompt,
    interpret_response,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
QUESTIONS_FILE = PROJECT_ROOT / "data" / "silver" / "answers.parquet"
EXPERIMENTS_DIR = PROJECT_ROOT / "data" / "silver" / "experiments"
MODEL_NAME = "Gemma-4-12b"
MAX_EXPERIMENT_CONCURRENCY = 2
RESULT_COLUMNS = [
    "experiment_id",
    "source_sha256",
    "sample_question_ids_sha256",
    "question_id",
    "model_name",
    "prompt_id",
    "prompt_version",
    "sample_stratum_id",
    "sampling_weight",
    "choice_order",
    "choice_order_sha256",
    "generation_parameters",
    "prompt_text",
    "raw_response",
    "interpreted_answer",
    "ai_correct",
    "format_valid",
    "letter_valid",
    "response_time",
    "prompt_tokens",
    "completion_tokens",
    "reasoning_tokens",
    "total_tokens",
    "rate_limit_retries",
    "rate_limit_wait_seconds",
    "finish_reason",
    "error",
    "thinking_status",
    "eligible_for_confirmatory_analysis",
    "evaluated_at",
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(4 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def exclusive_result_lock(path: Path):
    # Un seul processus d'expérience à la fois: la limite de deux requêtes
    # reste globale même si deux stratégies sont lancées en parallèle.
    lock_path = path.parents[2] / ".remote_runner.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(
                f"Une stratégie est déjà lancée pour {path.parents[2].name}; "
                "attendez sa fin avant de reprendre."
            ) from exc
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def write_immutable_json(path: Path, value: dict[str, Any]) -> None:
    payload = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    if path.exists():
        if path.read_bytes() != payload:
            raise ValueError(
                "La configuration de cette expérience existe déjà et diffère; "
                "choisissez un nouvel experiment_id."
            )
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(payload)
    temporary.replace(path)


def result_file(experiment_id: str, prompt_id: str, prompt_version: str) -> Path:
    return (
        EXPERIMENTS_DIR
        / experiment_id
        / "results"
        / MODEL_NAME
        / f"{prompt_id}-v{prompt_version}.parquet"
    )


def load_experiment_results(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    frame = pd.read_parquet(path)
    missing = sorted(set(RESULT_COLUMNS) - set(frame.columns))
    if missing:
        raise ValueError("Schéma de résultats expérimental incomplet : " + ", ".join(missing))
    if frame["question_id"].astype(str).duplicated().any():
        raise ValueError(f"Résultats expérimentaux dupliqués dans {path.name}.")
    return {
        str(row["question_id"]): {
            key: (None if pd.isna(value) else value)
            for key, value in row.items()
        }
        for row in frame[RESULT_COLUMNS].to_dict(orient="records")
    }


def save_experiment_results(records: dict[str, dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(records.values(), columns=RESULT_COLUMNS)
    for column in ("ai_correct", "format_valid", "letter_valid", "eligible_for_confirmatory_analysis"):
        frame[column] = pd.array(frame[column], dtype="boolean")
    for column in ("sampling_weight", "response_time", "rate_limit_wait_seconds"):
        frame[column] = pd.array(frame[column], dtype="Float64")
    for column in (
        "prompt_tokens", "completion_tokens", "reasoning_tokens", "total_tokens",
        "rate_limit_retries",
    ):
        frame[column] = pd.array(frame[column], dtype="Int64")
    temporary = path.with_name(f".{path.name}.tmp")
    frame.to_parquet(temporary, engine="pyarrow", compression="zstd", index=False)
    temporary.replace(path)


def load_experiment_inputs(experiment_id: str) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    experiment_dir = EXPERIMENTS_DIR / experiment_id
    sample_path = experiment_dir / "sample_500.parquet"
    manifest_path = experiment_dir / "manifest.json"
    if not sample_path.is_file() or not manifest_path.is_file():
        raise FileNotFoundError(
            f"Échantillon ou manifeste absent pour {experiment_id}; "
            "créez-le avec src/experiment_design.py."
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sample = pd.read_parquet(sample_path)
    if manifest.get("experiment_id") != experiment_id:
        raise ValueError("L'identifiant du manifeste ne correspond pas à la commande.")
    if len(sample) != 500 or sample["question_id"].astype(str).duplicated().any():
        raise ValueError("L'échantillon doit contenir 500 question_id uniques.")
    current_hash = sha256_file(QUESTIONS_FILE)
    manifest_source = manifest.get("source_file")
    if manifest_source == "data/silver/answers.parquet":
        if manifest.get("source_sha256") != current_hash:
            raise ValueError(
                "L'OBT Silver a changé depuis la création de l'échantillon; "
                "créez une nouvelle expérience avec un nouvel experiment_id."
            )
    elif manifest_source != "data/silver/questions_clean.parquet":
        raise ValueError("Le manifeste référence une source Silver inconnue.")
    sample_hash = hashlib.sha256(
        "\n".join(sample["question_id"].astype(str)).encode("utf-8")
    ).hexdigest()
    if sample_hash != manifest.get("sample_question_ids_sha256"):
        raise ValueError("Les identifiants d'échantillon ne correspondent pas au manifeste.")
    if set(sample["experiment_id"].astype(str)) != {experiment_id}:
        raise ValueError("Les lignes de l'échantillon portent un autre experiment_id.")
    if set(sample["source_sha256"].astype(str)) != {str(manifest.get("source_sha256"))}:
        raise ValueError("L'empreinte des lignes de l'échantillon est incohérente.")
    if abs(float(sample["sampling_weight"].sum()) - int(manifest["population_size"])) > 1e-8:
        raise ValueError("La somme des poids ne correspond pas à la population.")

    obt = pd.read_parquet(QUESTIONS_FILE)
    questions = obt[
        ["question_id", "category", "difficulty", "type", "question", "correct_answer", "incorrect_answers"]
    ].drop_duplicates(subset=["question_id"])
    question_ids = set(sample["question_id"].astype(str))
    questions["question_id"] = questions["question_id"].astype(str)
    selected = questions[questions["question_id"].isin(question_ids)].copy()
    if len(selected) != 500 or set(selected["question_id"]) != question_ids:
        raise ValueError("Certains identifiants de l'échantillon ne sont plus dans Silver.")
    if "type" not in selected.columns:
        raise ValueError("La colonne Silver `type` est absente.")
    sample_by_id = sample.set_index(sample["question_id"].astype(str))
    selected_by_id = selected.set_index(selected["question_id"].astype(str))
    for sample_column, question_column in (
        ("category", "category"),
        ("difficulty", "difficulty"),
        ("question_type", "type"),
    ):
        if not sample_by_id[sample_column].astype(str).equals(
            selected_by_id.loc[sample_by_id.index, question_column].astype(str)
        ):
            raise ValueError(f"La strate {sample_column} de l'échantillon a changé.")
    return sample, selected, manifest


def generation_parameters(concurrency: int) -> str:
    return json.dumps(
        {
            "temperature": 0,
            "max_tokens": benchmark_api.MAX_REMOTE_GENERATED_TOKENS,
            "reasoning_effort": "none",
            "chat_template_kwargs": {"enable_thinking": False},
            "concurrency": concurrency,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def evaluate_one(
    row: dict[str, Any],
    sample_record: dict[str, Any],
    experiment_id: str,
    prompt_id: str,
    concurrency: int,
    source_sha256: str,
    sample_question_ids_sha256: str,
) -> dict[str, Any]:
    # Toujours reprendre la graine du prompt historique. Les quatre stratégies
    # voient donc exactement l'ordre qui produisait letter_choice_v1.
    choices = benchmark_api.shuffled_choices(row, LETTER_CHOICE_V1)
    allowed_letters = [letter for letter, _ in choices]
    choice_json = json.dumps(choices, ensure_ascii=False, separators=(",", ":"))
    choice_hash = hashlib.sha256(choice_json.encode("utf-8")).hexdigest()
    prompt_text = build_prompt(prompt_id, str(row["question"]), str(row["type"]), choices)
    started = time.perf_counter()
    evaluated_at = datetime.now(timezone.utc).isoformat()
    raw_response: str | None = None
    metadata: dict[str, Any] = {}
    error: str | None = None

    try:
        raw_response, metadata = benchmark_api.remote_chat_completion(MODEL_NAME, prompt_text)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"

    elapsed = time.perf_counter() - started
    format_valid: bool | None = None
    letter_valid: bool | None = None
    interpreted_answer: str | None = None
    ai_correct: bool | None = None
    if error is None and raw_response is not None:
        format_valid, letter_valid, interpreted_answer = interpret_response(
            prompt_id, raw_response, allowed_letters
        )
        answer_by_letter = dict(choices)
        ai_correct = bool(
            letter_valid
            and benchmark_api.normalize_answer(answer_by_letter[interpreted_answer])
            == benchmark_api.normalize_answer(row["correct_answer"])
        )

    reasoning_tokens = metadata.get("reasoning_tokens")
    if reasoning_tokens is None:
        thinking_status = "reasoning_metadata_unavailable"
    elif int(reasoning_tokens) == 0:
        thinking_status = "zero_reasoning_tokens_reported"
    else:
        thinking_status = "nonzero_reasoning_tokens_reported"

    return {
        "experiment_id": experiment_id,
        "source_sha256": source_sha256,
        "sample_question_ids_sha256": sample_question_ids_sha256,
        "question_id": str(row["question_id"]),
        "model_name": MODEL_NAME,
        "prompt_id": prompt_id,
        "prompt_version": PROMPT_VERSIONS[prompt_id],
        "sample_stratum_id": sample_record["stratum_id"],
        "sampling_weight": float(sample_record["sampling_weight"]),
        "choice_order": choice_json,
        "choice_order_sha256": choice_hash,
        "generation_parameters": generation_parameters(concurrency),
        "prompt_text": prompt_text,
        "raw_response": raw_response,
        "interpreted_answer": interpreted_answer,
        "ai_correct": ai_correct,
        "format_valid": format_valid,
        "letter_valid": letter_valid,
        "response_time": elapsed,
        "prompt_tokens": metadata.get("prompt_tokens"),
        "completion_tokens": metadata.get("completion_tokens"),
        "reasoning_tokens": reasoning_tokens,
        "total_tokens": metadata.get("total_tokens"),
        "rate_limit_retries": metadata.get("rate_limit_retries"),
        "rate_limit_wait_seconds": metadata.get("rate_limit_wait_seconds"),
        "finish_reason": metadata.get("finish_reason"),
        "error": error,
        "thinking_status": thinking_status,
        "eligible_for_confirmatory_analysis": error is None and thinking_status == "zero_reasoning_tokens_reported",
        "evaluated_at": evaluated_at,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--model", required=True, choices=(MODEL_NAME,))
    parser.add_argument("--prompt", required=True, choices=EXPERIMENT_PROMPT_IDS)
    parser.add_argument("--concurrency", type=int, default=2, choices=(1, 2))
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", args.experiment_id):
        parser.error("--experiment-id ne doit contenir que lettres, chiffres, point, tiret ou underscore.")
    return args


def run_prompt(
    args: argparse.Namespace,
    sample: pd.DataFrame,
    questions: pd.DataFrame,
    manifest: dict[str, Any],
    output: Path,
) -> int:
    prompt_version = PROMPT_VERSIONS[args.prompt]
    records = load_experiment_results(output)
    expected_parameters = generation_parameters(args.concurrency)
    if records:
        identity = (args.experiment_id, MODEL_NAME, args.prompt, prompt_version)
        for record in records.values():
            if tuple(record[key] for key in ("experiment_id", "model_name", "prompt_id", "prompt_version")) != identity:
                raise ValueError("Le fichier de reprise contient une autre expérience ou configuration.")
            if record["generation_parameters"] != expected_parameters:
                raise ValueError("Les paramètres diffèrent du fichier de reprise de cette stratégie.")

    sample_by_id = {
        str(record["question_id"]): record
        for record in sample.to_dict(orient="records")
    }
    tasks = [
        row
        for row in questions.to_dict(orient="records")
        if str(row["question_id"]) not in records or records[str(row["question_id"])].get("error")
    ]
    total_remaining = len(tasks)
    started_total = time.perf_counter()
    failed = False
    print(
        f"Expérience {args.experiment_id} — {args.prompt} v{prompt_version}: "
        f"{total_remaining}/{len(sample)} question(s) restante(s), concurrence {args.concurrency}."
    )

    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        futures = {
            executor.submit(
                evaluate_one,
                row,
                sample_by_id[str(row["question_id"])],
                args.experiment_id,
                args.prompt,
                args.concurrency,
                manifest["source_sha256"],
                manifest["sample_question_ids_sha256"],
            ): row
            for row in tasks
        }
        for completed, future in enumerate(as_completed(futures), start=1):
            row = futures[future]
            result = future.result()
            records[str(row["question_id"])] = result
            save_experiment_results(records, output)
            if result["thinking_status"] == "nonzero_reasoning_tokens_reported":
                print(
                    f"ALERTE: {row['question_id']} rapporte des tokens de raisonnement; "
                    "la réponse est sauvegardée mais exclue de l'analyse confirmatoire.",
                    file=sys.stderr,
                )
            if result["error"]:
                failed = True
                print(
                    f"Erreur sur {row['question_id']}: {result['error']}", file=sys.stderr
                )
            if completed % 10 == 0 or completed == total_remaining:
                elapsed = time.perf_counter() - started_total
                rate = completed / elapsed if elapsed else 0.0
                eta_seconds = (total_remaining - completed) / rate if rate else 0.0
                print(
                    f"Progression: {completed}/{total_remaining} nouvelle(s) réponse(s); "
                    f"estimation restante {eta_seconds / 60:.1f} min."
                )

    counts = pd.DataFrame(records.values())["thinking_status"].value_counts(dropna=False).to_dict() if records else {}
    print(f"Résultats enregistrés: {output}")
    print(f"Statuts des métadonnées thinking pour les réponses sauvegardées: {counts}")
    if failed:
        print("Des erreurs techniques restent enregistrées; relancer la même commande les reprend.")
        return 1
    print("Relancer la même commande reprend les questions restantes sans répéter les réponses réussies.")
    return 0


def main() -> int:
    args = parse_args()
    benchmark_api.load_env_file()
    sample, questions, manifest = load_experiment_inputs(args.experiment_id)
    prompt_version = PROMPT_VERSIONS[args.prompt]
    output = result_file(args.experiment_id, args.prompt, prompt_version)
    run_config = {
        "experiment_id": args.experiment_id,
        "source_sha256": manifest["source_sha256"],
        "sample_question_ids_sha256": manifest["sample_question_ids_sha256"],
        "model_name": MODEL_NAME,
        "prompts": PROMPT_VERSIONS,
        "generation_parameters": json.loads(generation_parameters(args.concurrency)),
    }
    with exclusive_result_lock(output):
        write_immutable_json(output.parents[2] / "run_config.json", run_config)
        return run_prompt(args, sample, questions, manifest, output)


if __name__ == "__main__":
    raise SystemExit(main())
