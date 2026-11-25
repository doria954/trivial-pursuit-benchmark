"""Copie atomiquement les fichiers Silver avant un build dbt."""

from __future__ import annotations

import hashlib
import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SILVER_DIR = PROJECT_ROOT / "data" / "silver"
SNAPSHOT_DIR = PROJECT_ROOT / "data" / "gold" / "source_snapshots"
CHUNK_SIZE = 4 * 1024 * 1024


def current_remote_file() -> Path:
    """Choisit le Parquet courant Gemma-4, jamais une sauvegarde .before-*"""
    candidates = sorted(
        path
        for path in SILVER_DIR.joinpath("remote_responses").glob(
            "Gemma-4-12b-*_letter_choice_v1.parquet"
        )
        if path.is_file() and ".before-" not in path.name
    )
    if len(candidates) != 1:
        raise RuntimeError(
            "Un seul Parquet courant Gemma-4-12b est attendu; "
            f"{len(candidates)} fichier(s) correspondent au motif."
        )
    return candidates[0]


def copy_snapshot(source: Path, destination: Path) -> dict[str, object]:
    """Copie depuis un descripteur ouvert vers un fichier temporaire, puis remplace."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.tmp")
    digest = hashlib.sha256()
    copied_bytes = 0

    try:
        with source.open("rb") as source_file, temporary.open("wb") as target_file:
            source_stat = os.fstat(source_file.fileno())
            while chunk := source_file.read(CHUNK_SIZE):
                target_file.write(chunk)
                digest.update(chunk)
                copied_bytes += len(chunk)
            target_file.flush()
            os.fsync(target_file.fileno())
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    return {
        "source": source.relative_to(PROJECT_ROOT).as_posix(),
        "snapshot": destination.relative_to(PROJECT_ROOT).as_posix(),
        "size_bytes": copied_bytes,
        "sha256": digest.hexdigest(),
        "source_mtime_utc": datetime.fromtimestamp(
            source_stat.st_mtime, timezone.utc
        ).isoformat(),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--experiment-id",
        help="Ajoute à la photographie les résultats d'une expérience donnée.",
    )
    args = parser.parse_args()
    if args.experiment_id and not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", args.experiment_id
    ):
        parser.error("--experiment-id contient des caractères non autorisés.")
    return args


def main() -> None:
    args = parse_args()
    sources = [
        (SILVER_DIR / "questions_clean.parquet", SNAPSHOT_DIR / "questions_clean.parquet"),
        (SILVER_DIR / "ai_responses.parquet", SNAPSHOT_DIR / "ai_responses_local.parquet"),
        (
            current_remote_file(),
            SNAPSHOT_DIR / "ai_responses_gemma4.parquet",
        ),
    ]
    missing = [str(source) for source, _ in sources if not source.is_file()]
    if missing:
        raise FileNotFoundError("Fichiers Silver absents : " + ", ".join(missing))

    experimental_files: list[Path] = []
    if args.experiment_id:
        result_dir = (
            SILVER_DIR
            / "experiments"
            / args.experiment_id
            / "results"
            / "Gemma-4-12b"
        )
        experimental_files = sorted(
            path for path in result_dir.glob("*.parquet") if path.is_file()
        )
        if not experimental_files:
            raise FileNotFoundError(
                f"Aucun résultat expérimental Parquet pour {args.experiment_id}."
            )

    manifest = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": [copy_snapshot(source, target) for source, target in sources],
    }
    if args.experiment_id:
        experiment_snapshot_dir = SNAPSHOT_DIR / "experiments"
        manifest["experiment_id"] = args.experiment_id
        manifest["experimental_files"] = [
            copy_snapshot(
                source,
                experiment_snapshot_dir
                / f"{args.experiment_id}__{source.stem}.parquet",
            )
            for source in experimental_files
        ]
    manifest_path = SNAPSHOT_DIR / "manifest.json"
    temporary_manifest = manifest_path.with_name(f".{manifest_path.name}.tmp")
    try:
        temporary_manifest.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_manifest, manifest_path)
    except Exception:
        temporary_manifest.unlink(missing_ok=True)
        raise

    for file_info in manifest["files"]:
        print(f"Snapshot prêt : {file_info['snapshot']} ({file_info['size_bytes']:,} octets)")
    for file_info in manifest.get("experimental_files", []):
        print(f"Snapshot expérimental : {file_info['snapshot']} ({file_info['size_bytes']:,} octets)")
    print(f"Manifeste : {manifest_path.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
