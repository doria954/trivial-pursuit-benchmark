"""Crée une archive reproductible des deux sources Bronze nécessaires à l'OBT."""

from __future__ import annotations

import hashlib
import json
import os
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = Path(
    os.environ.get(
        "OBT_DISTRIBUTION_DIR",
        str(Path.home() / "backups/trivial-pursuit-benchmark/data/local_distribution"),
    )
)
OUTPUT = OUTPUT_DIR / "obt-reconstruction-v1.zip"
SOURCE_FILES = (
    Path("data/bronze/questions_raw.csv"),
    Path("data/bronze/answers.csv"),
)
ARCHIVE_FILES = (
    Path("MANIFEST.json"),
    Path("SHA256SUMS"),
    Path("DATA_NOTICE.txt"),
    *SOURCE_FILES,
)
DATA_NOTICE = """Données nécessaires à la reconstruction locale de Silver OBT et de Gold.

Open Trivia Database (OpenTDB) : attribution requise; les données API sont sous
CC BY-SA 4.0. La réponse Gemma 3 a été générée localement avec Ollama.

Les réponses distantes incluses dans answers.csv proviennent du serveur
d'inférence fourni dans le cadre du projet. Les conditions de redistribution
du service n'ont pas été établies dans le dépôt. Cette archive est préparée
pour le transfert de travail explicitement demandé au professeur; elle reste
locale et ne doit pas être publiée sans vérification des droits.

answers.csv est une reconstruction depuis des enregistrements Silver conservés,
pas une capture intégrale des réponses HTTP originales. Les informations
historiques non enregistrées ne sont pas inventées.
"""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_entries() -> dict[str, bytes]:
    data = {path.as_posix(): (ROOT / path).read_bytes() for path in SOURCE_FILES}
    manifest = {
        "format": "trivial-pursuit-benchmark-obt-v1",
        "files": [
            {"path": name, "size_bytes": len(payload), "sha256": sha256(payload)}
            for name, payload in sorted(data.items())
        ],
        "rebuild_command": "python src/build_silver_obt.py",
    }
    checksums = "".join(
        f"{sha256(payload)}  {name}\n" for name, payload in sorted(data.items())
    )
    entries = {
        "MANIFEST.json": (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode(),
        "SHA256SUMS": checksums.encode(),
        "DATA_NOTICE.txt": DATA_NOTICE.encode(),
        **data,
    }
    return {name: entries[name] for name in (p.as_posix() for p in ARCHIVE_FILES)}


def main() -> None:
    missing = [str(path) for path in SOURCE_FILES if not (ROOT / path).is_file()]
    if missing:
        raise FileNotFoundError("CSV Bronze absents : " + ", ".join(missing))
    entries = build_entries()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_name(f".{OUTPUT.name}.tmp")
    try:
        with zipfile.ZipFile(
            temporary, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
        ) as archive:
            for name, payload in entries.items():
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        temporary.replace(OUTPUT)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    print(f"Archive créée : {OUTPUT}")
    print(f"Fichiers : {len(entries)}; taille : {OUTPUT.stat().st_size:,} octets")
    for name, payload in entries.items():
        print(f"{name}: {len(payload):,} octets, SHA-256 {sha256(payload)}")


if __name__ == "__main__":
    main()
