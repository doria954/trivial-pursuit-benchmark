"""Évalue un modèle local Ollama ou distant compatible OpenAI."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
import random
import re
import sys
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import ollama
import numpy as np
import pandas as pd
import requests

from prompts import HISTORICAL_PROMPT_IDS, build_prompt


BASE_DIR = Path(__file__).resolve().parents[1]
SOURCE_FILE = BASE_DIR / "data" / "silver" / "answers.parquet"
RESULTS_FILE = BASE_DIR / "data" / "silver" / "ai_responses.parquet"
REMOTE_RESULTS_DIR = BASE_DIR / "data" / "silver" / "remote_responses"
ENV_FILE = BASE_DIR / ".env"
CHECKPOINT_EVERY = 10
MODEL_CONTEXT_TOKENS = 1024
MAX_GENERATED_TOKENS = 8
MAX_REMOTE_GENERATED_TOKENS = 64
MAX_REMOTE_CONCURRENCY = 4
RATE_LIMIT_RETRIES = 5

SOURCE_COLUMNS = {
    "question_id",
    "type",
    "question",
    "correct_answer",
    "incorrect_answers",
}
OUTPUT_COLUMNS = [
    "question_id",
    "model_name",
    "prompt_id",
    "prompt_text",
    "ai_answer",
    "ai_correct",
    "response_time",
    "format_valid",
    "error",
    "evaluated_at",
    "finish_reason",
    "completion_tokens",
    "reasoning_tokens",
]
OPTIONAL_OUTPUT_COLUMNS = ("finish_reason", "completion_tokens", "reasoning_tokens")
RESULT_KEY = ("question_id", "model_name", "prompt_id")
ANSWER_PATTERN = re.compile(r"^[A-Z]+$")


def normalize_answer(value: Any) -> str:
    """Normalise les espaces et la casse pour comparer deux réponses."""
    return " ".join(str(value).split()).casefold()


def parse_incorrect_answers(value: Any) -> list[str]:
    """Accepte les listes Silver et leur représentation JSON si nécessaire."""
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if isinstance(value, (list, tuple)):
        return [str(answer) for answer in value]
    if value is None or pd.isna(value):
        return []
    if isinstance(value, str):
        parsed = json.loads(value)
        if parsed is None:
            return []
        if isinstance(parsed, list):
            return [str(answer) for answer in parsed]
    raise ValueError("incorrect_answers doit être une liste ou une chaîne JSON de liste")


def shuffled_choices(row: dict[str, Any], prompt_id: str) -> list[tuple[str, str]]:
    """Mélange les options avec une graine stable, sans marquer la bonne réponse."""
    question_type = str(row["type"]).casefold()
    if question_type == "boolean":
        answers = ["True", "False"]
    else:
        answers = [str(row["correct_answer"])]
        answers.extend(parse_incorrect_answers(row["incorrect_answers"]))

    seed_text = f'{row["question_id"]}:{prompt_id}'.encode("utf-8")
    seed = int.from_bytes(hashlib.sha256(seed_text).digest()[:8], "big")
    random.Random(seed).shuffle(answers)
    if len(answers) > 26:
        raise ValueError("Le nombre d'options dépasse les lettres prises en charge")
    return [(chr(ord("A") + index), answer) for index, answer in enumerate(answers)]


def result_key(record: dict[str, Any]) -> tuple[str, str, str]:
    return tuple(str(record[column]) for column in RESULT_KEY)  # type: ignore[return-value]


def load_results(
    results_file: Path,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Charge l'historique pour reprendre sans doublonner les évaluations."""
    if not results_file.exists():
        return {}

    existing = pd.read_parquet(results_file)
    missing = [
        column
        for column in OUTPUT_COLUMNS
        if column not in existing.columns and column not in OPTIONAL_OUTPUT_COLUMNS
    ]
    if missing:
        raise ValueError(
            f"Colonnes manquantes dans {results_file.name} : {', '.join(missing)}"
        )

    for column in OPTIONAL_OUTPUT_COLUMNS:
        if column not in existing.columns:
            existing[column] = None

    records: dict[tuple[str, str, str], dict[str, Any]] = {}
    for record in existing[OUTPUT_COLUMNS].to_dict(orient="records"):
        clean_record = {
            column: (None if pd.isna(value) else value)
            for column, value in record.items()
        }
        records[result_key(clean_record)] = clean_record
    return records


def save_results(
    records: dict[tuple[str, str, str], dict[str, Any]], results_file: Path
) -> None:
    """Écrit un Parquet temporaire, puis remplace le résultat de façon atomique."""
    results_file.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(records.values(), columns=OUTPUT_COLUMNS)
    frame["ai_correct"] = pd.array(frame["ai_correct"], dtype="boolean")
    frame["format_valid"] = pd.array(frame["format_valid"], dtype="boolean")
    frame["response_time"] = pd.array(frame["response_time"], dtype="Float64")
    temp_file = results_file.with_name(f".{results_file.name}.tmp")
    frame.to_parquet(temp_file, engine="pyarrow", compression="zstd", index=False)
    temp_file.replace(results_file)


def evaluated_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_env_file() -> None:
    """Charge les variables simples du fichier .env sans écraser l'environnement."""
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name and name not in os.environ:
            os.environ[name] = value


def remote_base_url() -> str:
    return os.getenv("LLM_PROXY_BASE_URL", "https://ai.chalumoid.fr/v1").rstrip("/")


def remote_headers() -> dict[str, str]:
    api_key = os.getenv("LLM_PROXY_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "Clé absente : renseignez LLM_PROXY_API_KEY dans le fichier .env."
        )
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


def list_remote_models() -> list[str]:
    """Récupère les identifiants de modèles exposés par le proxy."""
    response = requests.get(
        f"{remote_base_url()}/models", headers=remote_headers(), timeout=30
    )
    if not response.ok:
        raise RuntimeError(f"Liste des modèles indisponible (HTTP {response.status_code}).")
    payload = response.json()
    return [str(item["id"]) for item in payload.get("data", []) if item.get("id")]


def retry_after_seconds(response: requests.Response, attempt: int) -> float:
    """Respecte Retry-After; sinon applique une attente exponentielle."""
    value = response.headers.get("Retry-After")
    if value:
        try:
            return max(0.0, float(value))
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(value)
                return max(0.0, (retry_at - datetime.now(retry_at.tzinfo)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    return float(2**attempt)


def remote_chat_completion(
    model_name: str, prompt_text: str
) -> tuple[str, dict[str, Any]]:
    """Appelle le proxy et réessaie les limites de débit et erreurs serveur."""
    total_retry_wait = 0.0
    for attempt in range(RATE_LIMIT_RETRIES):
        response = requests.post(
            f"{remote_base_url()}/chat/completions",
            headers=remote_headers(),
            json={
                "model": model_name,
                "messages": [{"role": "user", "content": prompt_text}],
                "temperature": 0,
                "max_tokens": MAX_REMOTE_GENERATED_TOKENS,
                "reasoning_effort": "none",
                "chat_template_kwargs": {"enable_thinking": False},
            },
            timeout=120,
        )
        if response.status_code == 429 or response.status_code in (500, 502, 503, 504):
            if attempt + 1 == RATE_LIMIT_RETRIES:
                raise RuntimeError(
                    f"Proxy distant indisponible après {RATE_LIMIT_RETRIES} essais "
                    f"(HTTP {response.status_code})."
                )
            delay = retry_after_seconds(response, attempt) + random.uniform(0, 0.25)
            total_retry_wait += delay
            time.sleep(delay)
            continue
        if not response.ok:
            raise RuntimeError(f"Proxy distant indisponible (HTTP {response.status_code}).")

        payload = response.json()
        choice = payload["choices"][0]
        message = choice.get("message") or {}
        content = message.get("content") or ""
        usage = payload.get("usage") or {}
        return str(content), {
            "finish_reason": choice.get("finish_reason"),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get(
                "reasoning_tokens"
            ),
            "total_tokens": usage.get("total_tokens"),
            "rate_limit_retries": attempt,
            "rate_limit_wait_seconds": total_retry_wait,
        }
    raise RuntimeError("Proxy distant indisponible après les tentatives configurées.")


def remote_results_file(model_name: str, prompt_id: str) -> Path:
    """Sépare les résultats distants par modèle et prompt, sans toucher à l'historique local."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", model_name).strip("._-") or "model"
    digest = hashlib.sha256(model_name.encode("utf-8")).hexdigest()[:8]
    return REMOTE_RESULTS_DIR / f"{slug[:80]}-{digest}_{prompt_id}.parquet"


def evaluate_question(
    row: dict[str, Any], model_name: str, prompt_id: str, provider: str
) -> dict[str, Any]:
    """Interroge une fois le fournisseur choisi puis évalue la réponse."""
    choices = shuffled_choices(row, prompt_id)
    prompt_text = build_prompt(prompt_id, str(row["question"]), str(row["type"]), choices)
    started_at = time.perf_counter()
    response_metadata: dict[str, Any] = {}

    try:
        if provider == "ollama":
            response = ollama.generate(
                model=model_name,
                prompt=prompt_text,
                options={
                    "temperature": 0,
                    "num_ctx": MODEL_CONTEXT_TOKENS,
                    "num_predict": MAX_GENERATED_TOKENS,
                },
            )
            raw_answer = (
                response.response if hasattr(response, "response") else response["response"]
            )
        else:
            raw_answer, response_metadata = remote_chat_completion(model_name, prompt_text)
    except Exception as exc:
        elapsed = time.perf_counter() - started_at
        return {
            "question_id": str(row["question_id"]),
            "model_name": model_name,
            "prompt_id": prompt_id,
            "prompt_text": prompt_text,
            "ai_answer": None,
            "ai_correct": None,
            "response_time": elapsed,
            "format_valid": None,
            "error": f"{type(exc).__name__}: {exc}",
            "evaluated_at": evaluated_at(),
            "finish_reason": response_metadata.get("finish_reason"),
            "completion_tokens": response_metadata.get("completion_tokens"),
            "reasoning_tokens": response_metadata.get("reasoning_tokens"),
        }

    elapsed = time.perf_counter() - started_at
    raw_answer = str(raw_answer)
    parsed_answer = raw_answer.strip().upper()
    choice_by_letter = dict(choices)
    format_valid = bool(
        ANSWER_PATTERN.fullmatch(parsed_answer) and parsed_answer in choice_by_letter
    )
    ai_correct = bool(
        format_valid
        and normalize_answer(choice_by_letter[parsed_answer])
        == normalize_answer(row["correct_answer"])
    )

    return {
        "question_id": str(row["question_id"]),
        "model_name": model_name,
        "prompt_id": prompt_id,
        "prompt_text": prompt_text,
        "ai_answer": raw_answer,
        "ai_correct": ai_correct,
        "response_time": elapsed,
        "format_valid": format_valid,
        "error": None,
        "evaluated_at": evaluated_at(),
        "finish_reason": response_metadata.get("finish_reason"),
        "completion_tokens": response_metadata.get("completion_tokens"),
        "reasoning_tokens": response_metadata.get("reasoning_tokens"),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Évalue un modèle local Ollama ou distant."
    )
    parser.add_argument(
        "--provider",
        choices=("ollama", "openai"),
        default="ollama",
        help="Fournisseur (par défaut : Ollama local)",
    )
    parser.add_argument("--model", help="Identifiant du modèle (Ollama ou proxy distant)")
    parser.add_argument(
        "--prompt",
        choices=HISTORICAL_PROMPT_IDS,
        default=HISTORICAL_PROMPT_IDS[0],
        help="Identifiant du prompt à utiliser",
    )
    parser.add_argument(
        "--questions",
        type=int,
        help="Nombre maximal de premières questions à traiter (par défaut : toutes)",
    )
    parser.add_argument(
        "--list-models",
        action="store_true",
        help="Affiche les modèles distants et quitte (avec --provider openai)",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=1,
        help=f"Requêtes distantes simultanées (1 à {MAX_REMOTE_CONCURRENCY}, défaut : 1)",
    )
    parser.add_argument(
        "--retry-invalid",
        action="store_true",
        help="Réévalue uniquement les réponses distantes déjà présentes mais invalides",
    )
    args = parser.parse_args()
    if args.questions is not None and args.questions < 1:
        parser.error("--questions doit être supérieur ou égal à 1")
    if not 1 <= args.concurrency <= MAX_REMOTE_CONCURRENCY:
        parser.error(f"--concurrency doit être compris entre 1 et {MAX_REMOTE_CONCURRENCY}")
    return args


def main() -> int:
    args = parse_args()
    load_env_file()
    if args.list_models:
        if args.provider != "openai":
            raise ValueError("--list-models nécessite --provider openai.")
        for model in list_remote_models():
            print(model)
        return 0
    if args.retry_invalid and args.provider != "openai":
        raise ValueError("--retry-invalid est réservé aux résultats distants.")
    if args.provider == "openai" and not args.model:
        raise ValueError("Indiquez --model avec un identifiant obtenu via --list-models.")
    model_name = args.model or "gemma3:1b"

    results_file = (
        RESULTS_FILE
        if args.provider == "ollama"
        else remote_results_file(model_name, args.prompt)
    )
    if not SOURCE_FILE.exists():
        raise FileNotFoundError(f"Fichier Silver introuvable : {SOURCE_FILE}")

    source = pd.read_parquet(SOURCE_FILE)
    source = source.drop_duplicates(subset=["question_id"], keep="first")
    missing = sorted(SOURCE_COLUMNS - set(source.columns))
    if missing:
        raise ValueError(f"Colonnes manquantes dans le fichier Silver : {', '.join(missing)}")
    if args.questions is not None:
        source = source.head(args.questions)

    records = load_results(results_file)
    tasks: list[dict[str, Any]] = []
    for row in source.to_dict(orient="records"):
        row["question_id"] = str(row["question_id"])
        previous = records.get((row["question_id"], model_name, args.prompt))
        if args.retry_invalid:
            # Cette option ne traite jamais de question absente de l'historique.
            if (
                previous is not None
                and not previous.get("error")
                and not bool(previous.get("format_valid"))
            ):
                tasks.append(row)
            continue
        if previous is not None and not previous.get("error"):
            continue
        tasks.append(row)

    completed = 0
    failed = False
    worker_count = args.concurrency if args.provider == "openai" else 1
    try:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = {
                executor.submit(
                    evaluate_question, row, model_name, args.prompt, args.provider
                ): row
                for row in tasks
            }
            for future in as_completed(futures):
                row = futures[future]
                result = future.result()
                key = (row["question_id"], model_name, args.prompt)
                records[key] = result
                completed += 1
                # Sauvegarde atomique à chaque réponse, y compris en mode parallèle.
                save_results(records, results_file)
                if result["error"]:
                    failed = True
                    print(
                        f"Erreur {args.provider} sur la question {row['question_id']} : {result['error']}",
                        file=sys.stderr,
                    )
                elif completed % CHECKPOINT_EVERY == 0:
                    print(f"Progression : {completed}/{len(tasks)} question(s) traitée(s).")

    except KeyboardInterrupt:
        print("Interruption reçue; les réponses terminées ont été sauvegardées.")
        print("Relancez la même commande pour reprendre sans doublons.")
        return 130

    if args.retry_invalid and not tasks:
        print("Aucune réponse distante invalide à réévaluer.")
    if failed:
        print("Certaines requêtes ont échoué; relancez la même commande pour les reprendre.")
        return 1
    print(
        f"Terminé : {completed} nouvelle(s) évaluation(s); "
        f"résultats dans {results_file}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
