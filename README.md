# Trivial Pursuit – AI Benchmark

Projet académique de Mastère Big Data & IA visant à construire un pipeline de Data Engineering et à comparer des modèles d'IA sur des questions de culture générale.

Les questions sont fournies par [Open Trivia Database (OpenTDB)](https://opentdb.com/), une base communautaire gratuite. Les données OpenTDB sont publiées sous licence [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/). Toute redistribution doit conserver l'attribution et respecter le partage à l'identique prévu par cette licence.

Le dépôt conserve les 5 299 questions validées dans `data/bronze/questions_raw.csv` et les 5 299 questions nettoyées dans `data/silver/questions_clean.parquet` (compression ZSTD). Attribution : questions issues de l'Open Trivia Database (OpenTDB), https://opentdb.com/. Licence des données : CC BY-SA 4.0. Les fichiers locaux de reprise de collecte, qui peuvent contenir un jeton de session, restent exclus du dépôt.

## Objectifs envisagés

- Récupérer des questions depuis l'API OpenTDB.
- Organiser les données selon une architecture médaillon : Bronze, Silver et Gold.
- Traiter et stocker les données avec Python et Parquet.
- Les analyser avec DuckDB et dbt.
- Évaluer des modèles servis par Ollama.
- Présenter les résultats dans un tableau de bord Streamlit.

## Structure initiale

```text
data/
├── bronze/   # Données brutes OpenTDB
├── silver/   # Données nettoyées et normalisées
└── gold/     # Données préparées pour l'analyse et le tableau de bord
src/          # Code source du pipeline
tests/        # Tests du projet
dashboard/    # Application Streamlit
```

## Installation

Créer et activer un environnement virtuel Python, puis installer les dépendances des étapes réalisées :

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Étape 1 — Bronze

```bash
python src/collect_questions.py
```

Le collecteur respecte le délai demandé entre les appels OpenTDB et enregistre progressivement les données dans `data/bronze/questions_raw.csv`. Son état local de reprise et son journal de lot sont conservés dans `data/bronze/collection_state.json` et `data/bronze/collection_pending.json`; ces fichiers locaux, qui peuvent contenir un jeton de session, sont ignorés par Git.

## Étape 2 — Silver

Nettoyer les questions Bronze et produire le fichier Parquet compressé en ZSTD :

```bash
python src/clean_questions.py
```

Le script décode les entités HTML, normalise les textes et les catégories/types/difficultés, convertit `incorrect_answers` en liste, ajoute un `question_id` reproductible et signale les anomalies sans supprimer de lignes. Le résultat est écrit dans `data/silver/questions_clean.parquet`.

## Runtime local Ollama

Ollama est installé depuis l'archive Linux officielle dans `~/.local` (installation au niveau utilisateur). Les modèles sont stockés sur le disque D dans `/mnt/d/ollama/models`. Les variables `OLLAMA_NUM_PARALLEL=1` et `OLLAMA_MAX_LOADED_MODELS=1` limitent respectivement à une requête parallèle et un modèle chargé. Ces réglages sont ajoutés à `~/.bashrc`.

Après ouverture d'un nouveau terminal WSL (ou `source ~/.bashrc`), lancer le serveur dans un terminal :

```bash
ollama serve
```

Dans un second terminal, vérifier l'API et télécharger uniquement le modèle utilisé à cette étape :

```bash
curl http://localhost:11434/api/version
ollama pull gemma3:1b
```

Essai ponctuel avec le client Python du projet :

```bash
source .venv/bin/activate
python - <<'PY'
import time
import ollama

start = time.perf_counter()
result = ollama.generate(
    model="gemma3:1b",
    prompt="What is the capital of France? Answer only with the city name.",
    options={"temperature": 0},
)
print(result.response)
print(f"Temps de génération : {time.perf_counter() - start:.2f} s")
PY
```

Le benchmark complet, l'enrichissement IA, dbt et le tableau de bord seront réalisés dans les étapes suivantes.
