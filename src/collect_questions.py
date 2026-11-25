"""Collecte toutes les questions accessibles depuis l'API OpenTDB.

Les réponses sont conservées dans leur forme JSON d'origine (notamment les
entités HTML). L'écriture est progressive et les questions sont dédupliquées
sur les six champs exportés, car l'API ne fournit pas d'identifiant de question.
"""

from __future__ import annotations

import csv
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import requests

# Conserver l'affichage lot par lot même si stdout est redirigé vers un fichier/pipe.
sys.stdout.reconfigure(line_buffering=True)


BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data" / "bronze"
OUTPUT_FILE = DATA_DIR / "questions_raw.csv"
STATE_FILE = DATA_DIR / "collection_state.json"
PENDING_FILE = DATA_DIR / "collection_pending.json"

API_BASE = "https://opentdb.com"
COUNT_URL = f"{API_BASE}/api_count_global.php"
TOKEN_URL = f"{API_BASE}/api_token.php"
QUESTIONS_URL = f"{API_BASE}/api.php"

BATCH_SIZE = 50  # maximum autorisé par OpenTDB
REQUEST_INTERVAL = 6.0  # secondes entre les débuts de deux appels API
REQUEST_TIMEOUT = 30
CSV_COLUMNS = (
    "category",
    "type",
    "difficulty",
    "question",
    "correct_answer",
    "incorrect_answers",
)


class OpenTDBClient:
    """Petit client qui impose un intervalle minimal entre tous les appels."""

    def __init__(self) -> None:
        self.session = requests.Session()
        self.last_request_at: float | None = None

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        while True:
            if self.last_request_at is not None:
                elapsed = time.monotonic() - self.last_request_at
                if elapsed < REQUEST_INTERVAL:
                    time.sleep(REQUEST_INTERVAL - elapsed)
            self.last_request_at = time.monotonic()
            try:
                response = self.session.get(url, params=params, timeout=REQUEST_TIMEOUT)
                response.raise_for_status()
                return response.json()
            except requests.RequestException as exc:
                print(f"Erreur réseau ({exc}); nouvel essai après {REQUEST_INTERVAL:g} s.")
                # La prochaine itération attendra l'intervalle complet.
            except ValueError as exc:
                print(f"Réponse JSON invalide ({exc}); nouvel essai après {REQUEST_INTERVAL:g} s.")


def read_state() -> dict[str, Any]:
    if not STATE_FILE.exists():
        return {}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        print("État de reprise illisible; un nouveau token sera demandé.")
        return {}


def save_state(state: dict[str, Any]) -> None:
    """Remplace l'état de manière atomique pour limiter les fichiers tronqués."""
    write_json_atomically(STATE_FILE, state)


def write_json_atomically(path: Path, value: dict[str, Any]) -> None:
    temp_file = path.with_suffix(path.suffix + ".tmp")
    temp_file.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp_file, path)


def question_key(row: dict[str, Any]) -> tuple[str, ...]:
    """Clé stable basée sur les champs disponibles, pour éviter les doublons."""
    incorrect = row["incorrect_answers"]
    if isinstance(incorrect, str):
        incorrect = json.loads(incorrect)
    return (
        str(row["category"]),
        str(row["type"]),
        str(row["difficulty"]),
        str(row["question"]),
        str(row["correct_answer"]),
        json.dumps(incorrect, ensure_ascii=False, separators=(",", ":")),
    )


def load_existing_rows() -> tuple[list[dict[str, str]], set[tuple[str, ...]]]:
    if not OUTPUT_FILE.exists() or OUTPUT_FILE.stat().st_size == 0:
        return [], set()

    rows: list[dict[str, str]] = []
    keys: set[tuple[str, ...]] = set()
    with OUTPUT_FILE.open("r", encoding="utf-8", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        if tuple(reader.fieldnames or ()) != CSV_COLUMNS:
            raise ValueError(f"En-têtes inattendus dans {OUTPUT_FILE}; sauvegarde ou renommez ce fichier.")
        for row in reader:
            if None in row or any(row.get(column) is None for column in CSV_COLUMNS):
                print("Ligne CSV incomplète ignorée pendant la reprise.")
                continue
            try:
                key = question_key(row)
            except (json.JSONDecodeError, TypeError):
                print("Ligne CSV avec incorrect_answers invalide ignorée pendant la reprise.")
                continue
            if key not in keys:
                rows.append({column: row[column] for column in CSV_COLUMNS})
                keys.add(key)
    return rows, keys


def write_rows_atomically(rows: list[dict[str, str]]) -> None:
    """Réécrit le CSV via un fichier temporaire et remplace la version courante."""
    temp_file = OUTPUT_FILE.with_suffix(OUTPUT_FILE.suffix + ".tmp")
    with temp_file.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
        csv_file.flush()
        os.fsync(csv_file.fileno())
    os.replace(temp_file, OUTPUT_FILE)


def recover_pending_batch(
    rows: list[dict[str, str]], seen: set[tuple[str, ...]], state: dict[str, Any]
) -> dict[str, Any]:
    """Rejoue un lot journalisé si l'arrêt est survenu avant son commit complet."""
    if not PENDING_FILE.exists():
        return state
    pending = json.loads(PENDING_FILE.read_text(encoding="utf-8"))
    for row in pending["rows"]:
        key = question_key(row)
        if key not in seen:
            rows.append(row)
            seen.add(key)
    write_rows_atomically(rows)
    state = {
        "token": pending["token"],
        "session_retrieved": pending["session_retrieved"],
        "unique_questions": len(rows),
        "token_exhausted": False,
    }
    save_state(state)
    PENDING_FILE.unlink(missing_ok=True)
    print(f"Reprise : lot interrompu réconcilié; {len(rows):,} questions uniques.")
    return state


def get_token(client: OpenTDBClient) -> str:
    payload = client.get_json(TOKEN_URL, {"command": "request"})
    if payload.get("response_code") != 0 or not payload.get("token"):
        raise RuntimeError(f"Impossible d'obtenir un token OpenTDB : {payload}")
    return str(payload["token"])


def fetch_total_verified(client: OpenTDBClient) -> int:
    payload = client.get_json(COUNT_URL)
    try:
        return int(payload["overall"]["total_num_of_verified_questions"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError(f"Réponse inattendue de l'API de comptage : {payload}") from exc


def normalize_question(question: dict[str, Any]) -> dict[str, str]:
    return {
        "category": question["category"],
        "type": question["type"],
        "difficulty": question["difficulty"],
        "question": question["question"],
        "correct_answer": question["correct_answer"],
        "incorrect_answers": json.dumps(question["incorrect_answers"], ensure_ascii=False),
    }


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    client = OpenTDBClient()

    total_verified = fetch_total_verified(client)
    print(f"OpenTDB annonce {total_verified:,} questions vérifiées.")

    rows, seen = load_existing_rows()
    state = recover_pending_batch(rows, seen, read_state())
    token = state.get("token")
    already_complete = bool(
        token and state.get("token_exhausted") and len(rows) == total_verified
    )
    if already_complete:
        session_retrieved = int(state.get("session_retrieved", len(rows)))
        print(f"Collecte déjà complète : {len(rows):,} questions uniques sont persistées.")
    elif token and "session_retrieved" in state and not state.get("token_exhausted"):
        session_retrieved = int(state["session_retrieved"])
        print(
            f"Reprise du token : {session_retrieved:,} questions parcourues ; "
            f"{len(rows):,} questions uniques déjà présentes dans le CSV."
        )
    else:
        token = get_token(client)
        session_retrieved = 0
        state = {"token": token, "session_retrieved": session_retrieved, "token_exhausted": False}
        save_state(state)
        print("Nouveau token de session OpenTDB obtenu.")

    amount = min(BATCH_SIZE, max(1, total_verified - session_retrieved))
    while not already_complete:
        params = {"amount": amount, "token": token}
        payload = client.get_json(QUESTIONS_URL, params)
        code = payload.get("response_code")

        if code == 0:
            batch = payload.get("results", [])
            if not batch:
                print("OpenTDB a renvoyé un lot vide avec le code succès; arrêt de sécurité.")
                break
            added = 0
            for question in batch:
                row = normalize_question(question)
                key = question_key(row)
                if key not in seen:
                    rows.append(row)
                    seen.add(key)
                    added += 1

            next_session_retrieved = session_retrieved + len(batch)
            # Journaliser la réponse avant le CSV et le checkpoint du token. Au
            # redémarrage, un lot journalisé est rejoué de façon idempotente.
            write_json_atomically(
                PENDING_FILE,
                {"token": token, "session_retrieved": next_session_retrieved, "rows": batch},
            )
            write_rows_atomically(rows)
            session_retrieved = next_session_retrieved
            state = {
                "token": token,
                "session_retrieved": session_retrieved,
                "unique_questions": len(rows),
                "token_exhausted": False,
            }
            save_state(state)
            PENDING_FILE.unlink(missing_ok=True)
            print(
                f"Progression : {len(rows):,} uniques ; lot reçu {len(batch)}, "
                f"nouvelles {added}. Session : {session_retrieved:,}/"
                f"{total_verified:,} vérifiées annoncées."
            )
            # Demander exactement le reste annoncé, notamment un dernier lot de
            # moins de 50, au lieu de laisser le token signaler l'épuisement trop tôt.
            amount = min(BATCH_SIZE, max(1, total_verified - session_retrieved))
            continue

        if code == 1:
            # La taille demandée excède le nombre restant. Diminuer le lot permet
            # de récupérer proprement les derniers éléments, jusqu'à un seul.
            if amount == 1:
                print("OpenTDB n'a plus de résultat avec une demande d'une question.")
                break
            amount = max(1, amount // 2)
            print(f"Dernier lot plus petit que demandé; nouvel essai avec {amount} question(s).")
            continue

        if code == 3:
            print("Token expiré ou invalide; obtention d'un nouveau token et reprise dédupliquée.")
            token = get_token(client)
            session_retrieved = 0
            state = {
                "token": token,
                "session_retrieved": session_retrieved,
                "unique_questions": len(rows),
                "token_exhausted": False,
            }
            save_state(state)
            amount = min(BATCH_SIZE, total_verified)
            continue

        if code == 4:
            print("Token épuisé : toutes les questions accessibles avec cette session ont été parcourues.")
            state = {
                "token": token,
                "session_retrieved": session_retrieved,
                "unique_questions": len(rows),
                "token_exhausted": True,
            }
            save_state(state)
            break

        if code == 5:
            print("Limitation de débit OpenTDB (code 5); attente de 6 secondes avant nouvel essai.")
            time.sleep(REQUEST_INTERVAL)
            continue

        raise RuntimeError(f"Code de réponse OpenTDB inattendu ({code}) : {payload}")

    # Relire le compteur en fin de collecte pour comparer au chiffre le plus récent.
    final_total_verified = fetch_total_verified(client)
    unique_count = len(seen)
    print(f"Collecte terminée : {unique_count:,} questions uniques dans {OUTPUT_FILE}.")
    print(f"Questions vérifiées annoncées au départ : {total_verified:,}.")
    print(f"Questions vérifiées annoncées à la fin : {final_total_verified:,}.")
    if unique_count != final_total_verified:
        print(
            f"ÉCART : {unique_count:,} questions uniques collectées contre "
            f"{final_total_verified:,} annoncées par OpenTDB "
            f"(différence {unique_count - final_total_verified:+,})."
        )
    else:
        print("Concordance : le nombre de questions collectées correspond au compteur vérifié OpenTDB.")


if __name__ == "__main__":
    main()
