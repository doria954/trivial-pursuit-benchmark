# Trivial Pursuit – AI Benchmark

Projet académique finalisé de Mastère Big Data & IA : pipeline de Data Engineering et comparaison de modèles d'IA sur un corpus de 5 299 questions OpenTDB.

Les questions sont fournies par [Open Trivia Database (OpenTDB)](https://opentdb.com/), une base communautaire gratuite. Les données OpenTDB sont publiées sous licence [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/). Toute redistribution doit conserver l'attribution et respecter le partage à l'identique prévu par cette licence.

Le projet conserve 5 299 questions Bronze dans `data/bronze/questions_raw.csv` et reconstruit 12 598 évaluations dans `data/bronze/answers.csv`. Le fichier Silver analytique unique est `data/silver/answers.parquet`, une OBT ZSTD de 12 598 lignes sur 5 299 questions. Le corpus conservé comprend 24 catégories, 4 510 QCM et 789 questions vrai/faux. Le jeton de collecte a été épuisé, mais les compteurs globaux OpenTDB annoncés avant et après n'ont pas été archivés : ce périmètre ne permet pas de revendiquer l'exhaustivité du catalogue. Attribution : Open Trivia Database (OpenTDB), https://opentdb.com/. Licence des données API : [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Les fichiers locaux de reprise, qui peuvent contenir un jeton de session, restent exclus du dépôt.

`answers.csv`, `answers.parquet`, Gold et les archives de données sont locaux et ignorés par Git. Les conditions de redistribution des réponses produites via le serveur d'inférence du professeur ne sont pas établies; le paquet de transfert `obt-reconstruction-v1.zip` est conservé hors du dépôt sous `~/backups/trivial-pursuit-benchmark/data/local_distribution/` et ne doit pas être publié sans vérification des droits. Un clone Git et ce paquet permettent de reconstruire Gold, les statistiques et le dashboard sans relancer les benchmarks ni appeler une API.

## Fonctionnalités livrées

- Récupérer des questions depuis l'API OpenTDB.
- Organiser les données selon une architecture médaillon : Bronze, Silver et Gold.
- Traiter et stocker les données avec Python et Parquet.
- Les analyser avec DuckDB et dbt.
- Évaluer des modèles servis par Ollama.
- Présenter les résultats dans un tableau de bord Streamlit.
- Comparer les résultats stricts et pondérés, les baselines, les stratégies, les positions de réponses et les métriques statistiques.

## Structure du projet

```text
data/
├── bronze/   # Données brutes OpenTDB
├── silver/   # OBT analytique Parquet ZSTD
└── gold/     # Base DuckDB
src/          # Code source du pipeline
dashboard/    # Application Streamlit multipage
dbt_project/  # Sources, modèles staging/intermediate/marts et profil DuckDB
documentation/ # Architecture, avancement, décisions et spécifications
```

## Installation

Créer et activer un environnement virtuel Python, puis installer les dépendances des étapes réalisées :

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Prérequis : Debian/WSL, Python 3.13 et les fichiers Silver requis ci-dessous. DuckDB, dbt Core/adapter, SciPy, Statsmodels, Streamlit et Plotly sont installés depuis `requirements.txt`. Ollama et le modèle local ne sont nécessaires que pour une nouvelle inférence locale. L'accès au proxy et une clé locale ne sont nécessaires que pour une inférence distante. La reconstruction Gold, l'analyse statistique et le dashboard n'envoient aucune requête de modèle.

## Étape 1 — Bronze

```bash
python src/collect_questions.py
```

Le collecteur respecte le délai demandé entre les appels OpenTDB et enregistre progressivement les données dans `data/bronze/questions_raw.csv`. Son état local de reprise et son journal de lot peuvent être conservés dans `data/bronze/collection_state.json` et `data/bronze/collection_pending.json`; ces fichiers peuvent contenir un jeton de session, sont ignorés par Git et masqués dans VS Code. L'ancien état a été conservé hors du dépôt.

Dans l'environnement d'origine, les réponses conservées avant la refonte peuvent être regroupées dans `data/bronze/answers.csv` sans relancer de modèle :

```bash
python src/build_bronze_answers.py
```

Ce CSV est une reconstruction des enregistrements Silver, pas une capture intégrale des réponses HTTP originales. Il distingue les deux benchmarks principaux des 2 000 évaluations expérimentales et conserve les colonnes sources. Les informations absentes des enregistrements historiques restent vides. Le script lit les Parquet conservés sous `~/backups/trivial-pursuit-benchmark/data/archive/pre-obt-20261126/silver/`; un autre emplacement peut être donné avec `OBT_HISTORICAL_SILVER_DIR`. Les sauvegardes `.before-*` et les copies Gold avaient été exclues de la reconstruction. Sur un clone neuf, extraire plutôt `answers.csv` depuis l'archive de transfert. Le CSV reste local et ignoré par Git.

## Étape 2 — Silver

Construire la table Silver dénormalisée compressée en ZSTD :

```bash
python src/build_silver_obt.py
```

Le script réutilise les fonctions de nettoyage et de génération de `question_id` de `src/clean_questions.py`, joint questions et évaluations par identifiant, vérifie les effectifs et l'unicité, puis écrit `data/silver/answers.parquet` de façon atomique avec ZSTD. L'ancienne commande `python src/clean_questions.py` reste un alias de ce constructeur.

## Étape 3 — Enrichissement IA

`src/benchmark.py` lit les questions distinctes de l'OBT Silver. Le prompt anglais est centralisé dans `src/prompts.py`. Les choix sont mélangés de manière reproductible à partir de `question_id` et de l'identifiant du prompt; la réponse attendue n'est jamais incluse dans le prompt. La température est à 0. Ollama garde sa limite de 8 tokens; les appels au proxy envoient une limite de 64 tokens, `reasoning_effort=none` et `chat_template_kwargs.enable_thinking=false`.

### Proxy distant compatible OpenAI

Le service fourni expose une API HTTP compatible avec le protocole OpenAI. L'adresse de base est `https://ai.chalumoid.fr/v1`; la liste des modèles se récupère avec `GET /models` (soit `https://ai.chalumoid.fr/v1/models`) et les réponses avec `POST /chat/completions` (soit `https://ai.chalumoid.fr/v1/chat/completions`). Les deux appels utilisent l'en-tête `Authorization: Bearer <clé>`.

La clé doit rester locale. Elle n'est jamais nécessaire dans une commande ni dans Git : ouvrez `.env` à la racine du projet et collez-la après `LLM_PROXY_API_KEY=`. Le fichier `.env` est exclu de Git. `.env.example` montre les noms des réglages, sans clé réelle. Le code lit aussi la variable `LLM_PROXY_API_KEY` de l'environnement si elle y est définie.

Pour afficher les modèles autorisés par votre clé :

```bash
python src/benchmark.py --provider openai --list-models
```

Copiez l'identifiant affiché tel quel pour une petite exécution :

```bash
python src/benchmark.py --provider openai --model NOM_DU_MODELE --prompt letter_choice_v1 --questions 10
```

Les appels distants autorisent jusqu'à 4 requêtes simultanées, mais restent séquentiels par défaut (`--concurrency 1`). Augmentez cette valeur seulement si le quota du proxy le permet. Les réponses `429` sont réessayées jusqu'à 5 fois, en respectant `Retry-After` ou avec une attente exponentielle. `reasoning_effort=none` est le paramètre documenté par le proxy; Gemma-4-12b nécessite aussi `chat_template_kwargs: {"enable_thinking": false}` pour couper le thinking du template. Un appel ponctuel a confirmé une réponse finale sans champ de raisonnement et avec zéro token de raisonnement.

Le fournisseur par défaut reste Ollama : `python src/benchmark.py --model gemma3:1b --prompt letter_choice_v1 --questions 10` conserve le comportement local. Les sorties de reprise de ces runners sont des fichiers de travail distincts; dbt ne les lit pas. Pour mettre de nouveaux résultats dans l'analytique, il faut d'abord les enregistrer dans Bronze, puis reconstruire l'OBT. L'option `--retry-invalid` ne relance que les résultats invalides déjà présents. Pour traiter les 5 299 questions, il suffit d'omettre `--questions`; cette exécution n'est pas requise pour reconstruire les métriques existantes.

Depuis la racine du projet, activer l'environnement Python. Si Ollama n'est pas déjà actif, le démarrer dans un terminal WSL séparé; ne pas relancer `ollama pull` si le modèle est déjà installé :

```bash
source .venv/bin/activate
ollama serve
```

Dans un autre terminal WSL, évaluer un petit échantillon :

```bash
cd /home/doria/projects/trivial-pursuit-benchmark
source .venv/bin/activate
python src/benchmark.py --model gemma3:1b --prompt letter_choice_v1 --questions 10
```

Pour évaluer les 5 299 questions, omettre `--questions 10` :

```bash
python src/benchmark.py --model gemma3:1b --prompt letter_choice_v1
```

Les résultats de ces commandes ne sont pas inclus dans `answers.parquet` automatiquement. La refonte livrée ne lance aucune évaluation; elle reconstruit l'OBT depuis les deux CSV Bronze.

## Étape 4 — Gold avec DuckDB et dbt

DuckDB conserve les tables analytiques dans `data/gold/benchmark.duckdb`. dbt lit directement la source unique `data/silver/answers.parquet`; il n'utilise pas de snapshots de fichiers dans Gold. La limite mémoire DuckDB est de 1 Gio et dbt utilise un thread.

Depuis la racine, activer `.venv`, créer le répertoire Gold s'il n'existe pas, puis construire les modèles et lancer leurs tests :

```bash
source .venv/bin/activate
mkdir -p data/gold
dbt build --project-dir dbt_project --profiles-dir dbt_project --vars '{"enable_experimental_models": true}'
```

Le lignage dbt est `sources → staging → intermediate → marts`. Les marts incluent `mart_global_performance`, `mart_category_performance`, `mart_difficulty_performance`, `mart_question_type`, `mart_model_performance`, `mart_prompt_performance`, `mart_response_time`, `mart_answer_quality` et `mart_answer_position_performance`. `int_answer_position` reconstruit les lettres et positions depuis les prompts conservés. Les marts dimensionnels exposent aussi la baseline `1/k` et son delta.

Le projet dbt ne comporte que trois dossiers de transformation : `models/staging/`, `models/intermediate/` et `models/marts/`. Les modèles d'expérience sont rangés dans ces étapes, activables avec `enable_experimental_models` et identifiés par le tag dbt `experimentation`; les modèles principaux portent `benchmark_principal`. Les schémas Gold `experimental_*` restent distincts pour préserver les consommateurs statistiques existants.

Les deux benchmarks principaux couvrent les mêmes 5 299 questions sans erreur technique. Les temps restent conditionnés par le matériel, le runtime, le réseau et la concurrence.

La validation de l'OBT porte sur **12 598 évaluations** : 10 598 principales (5 299 par modèle) et 2 000 expérimentales (500 par stratégie). Les périmètres restent séparés dans dbt. `dbt build` avec les modèles expérimentaux activés valide **17 modèles et 79 tests**, sans échec. L'inventaire vérifié des tables Gold et de leurs champs principaux est intégré à [`documentation/ARCHITECTURE.md`](documentation/ARCHITECTURE.md).

| Modèle | Bonnes réponses / 5 299 | Accuracy | Format valide | Latence moyenne | Erreurs techniques |
| --- | ---: | ---: | ---: | ---: | ---: |
| `gemma3:1b` (Ollama local) | 2 207 | 41,65 % | 100 % | 3,50 s | 0 |
| `Gemma-4-12b` (LM Studio distant) | 3 771 | 71,16 % | 99,64 % | 1,54 s | 0 |

Les 19 réponses Gemma 4 hors format restent comptées comme incorrectes; elles ne sont pas des erreurs techniques.

La base DuckDB et les résultats de réponses restent locaux et ignorés par Git. L'OBT distribuée via l'archive vérifiée suffit à reconstruire Gold sans appel API. Les détails des métriques sont dans `documentation/CURRENT.md`; les choix sont consignés dans `documentation/DECISIONS.md`.

## Étape 5 — Expérience de prompt sur 500 questions

L'échantillon historique `prompt-study-500-v1` reste conservé avec son manifeste et ses poids. Les nouveaux plans d'expérience lisent les questions distinctes depuis `answers.parquet`. Toute nouvelle sélection doit avoir un nouvel `experiment_id`, car l'empreinte de la source est maintenant celle de l'OBT :

```bash
source .venv/bin/activate
python src/experiment_design.py --experiment-id prompt-study-500-v1 --seed 20261125
```

Cette commande ne contacte aucun modèle. Pour lancer ultérieurement une stratégie distante, une commande distincte utilise seulement `Gemma-4-12b`, au plus deux requêtes simultanées et le même ordre de choix que le `letter_choice_v1` historique :

```bash
python src/experimental_benchmark.py --experiment-id prompt-study-500-v1 --model Gemma-4-12b --prompt letter_choice_v1 --concurrency 2
python src/experimental_benchmark.py --experiment-id prompt-study-500-v1 --model Gemma-4-12b --prompt few_shot_v1 --concurrency 2
python src/experimental_benchmark.py --experiment-id prompt-study-500-v1 --model Gemma-4-12b --prompt expert_v1 --concurrency 2
python src/experimental_benchmark.py --experiment-id prompt-study-500-v1 --model Gemma-4-12b --prompt structured_json_v1 --concurrency 2
```

Chaque stratégie écrit son propre Parquet sous `data/silver/experiments/<experiment_id>/results/Gemma-4-12b/`. Exécuter les commandes l'une après l'autre : un verrou unique par expérience empêche deux stratégies d'ouvrir chacune deux requêtes et de dépasser ensemble la limite de deux. Les réponses sont sauvegardées une par une; relancer la même commande reprend les erreurs sans renvoyer les réponses terminées. Une erreur 429 suit la règle de nouvelle tentative existante. Le runner conserve les réponses dont les métadonnées indiquent un raisonnement non nul ou indisponible, mais les exclut de l'analyse confirmatoire.

Les réponses historiques ne sont pas automatiquement recopiées dans le résultat expérimental : les paramètres de génération complets ne sont pas enregistrés sur chaque ligne historique. La même permutation de choix rend cette éventuelle réutilisation vérifiable, mais il faut confirmer toutes les conditions avant de réutiliser une réponse.

Les quatre résultats expérimentaux historiques sont déjà intégrés dans l'OBT, à raison de 500 réponses par stratégie. Pour reconstruire Gold, activer les modèles dbt expérimentaux :

```bash
dbt build --project-dir dbt_project --profiles-dir dbt_project --vars '{"enable_experimental_models": true}'
```

Les tests McNemar et Q de Cochran non pondérés sont secondaires et exploratoires pour cet échantillon disproportionné. Les résultats pondérés et leur incertitude respectent le plan stratifié; les réponses manquantes sont signalées. Le protocole complet se trouve dans `documentation/DECISIONS.md`.

Sur l'échantillon observé, les accuracies pondérées sont de 74,72 % pour `letter_choice_v1`, 74,44 % pour `few_shot_v1`, 74,42 % pour `expert_v1` et 37,84 % pour `structured_json_v1`. La stratégie JSON respecte le format dans 51 % des réponses. Ces chiffres décrivent l'expérience de 500 questions et ne remplacent pas le résultat complet du benchmark.

Le score JSON strict reste **204/500 (40,8 %)**. Une analyse diagnostique séparée retrouve **164** objets JSON enveloppés dans du Markdown et une lettre correcte dans une réponse explicative. Sur les 165 réponses récupérables, 129 sont correctes; 80 autres sorties sont ininterprétables. Parmi les 245 sorties non conformes, 81 ont `finish_reason=length`, dont 80 sont ininterprétables. Le score diagnostique sur 500 est 66,6 % (64,60 % pondéré), mais il ne remplace pas le score strict : les réponses brutes et `ai_correct` restent inchangés. Les détails des méthodes et les comparaisons appariées figurent dans `documentation/CURRENT.md`.

## Étape 6 — Analyses statistiques dans Gold

`src/statistical_analysis.py` lit les modèles Gold en lecture seule, puis écrit les résultats dans le schéma `statistics` de DuckDB. Chaque exécution reçoit un identifiant unique et s'ajoute à l'historique; elle ne remplace pas les résultats précédents. Les analyses complètes refusent les groupes incomplets. `--allow-partial` est réservé aux descriptifs provisoires et omet les tests.

Reconstruction finale des modèles Gold et des analyses :

```bash
source .venv/bin/activate
dbt build --project-dir dbt_project --profiles-dir dbt_project --vars '{"enable_experimental_models": true}'
python src/statistical_analysis.py --analysis-id IDENTIFIANT_UNIQUE --scope complete
python src/statistical_analysis.py --analysis-id IDENTIFIANT_UNIQUE --scope experiment --experiment-id prompt-study-500-v1
```

Remplacer chaque `IDENTIFIANT_UNIQUE` par une valeur distincte à chaque lancement. Les sorties sont dans `statistics.analysis_runs`, `statistics.descriptive_metrics`, `statistics.inferential_tests` et `statistics.exclusion_counts`. Les runs de référence sont `final-complete-v2-20261125`, `prompt-study-500-final-20261125` et `prompt-study-json-diagnostic-v2-20261125`.

Les analyses sont append-only : choisir un nouvel `analysis_id` à chaque reconstruction afin de conserver les runs antérieurs. La reproductibilité du run `prompt-study-json-diagnostic-v2-20261125` a été vérifiée à partir de Gold : 120 métriques et 11 tests reproduits sans différence. Les volumes et champs principaux des tables sont inventoriés dans [`documentation/ARCHITECTURE.md`](documentation/ARCHITECTURE.md).

Les IC de Wilson du benchmark complet sont indicatifs sous un modèle de répétition : les 5 299 questions observées forment ici un recensement. Le test apparié Gemma 3/Gemma 4 exclut une réponse Gemma 4 avec 145 tokens de raisonnement; les 5 299 réponses restent présentes dans les descriptifs, mais le test porte sur 5 298 paires. Pour les stratégies, l'accuracy est pondérée par strate avec correction de population finie; les intervalles des différences appariées utilisent le même plan. McNemar exact et Cochran Q restent non pondérés et exploratoires. Les détails, métriques et réserves figurent dans `documentation/CURRENT.md` et `documentation/DECISIONS.md`.

## Runtime local Ollama

Ollama est installé depuis l'archive Linux officielle dans `~/.local` (installation au niveau utilisateur). Les modèles sont stockés sur le disque D dans `/mnt/d/ollama/models`. Les variables `OLLAMA_NUM_PARALLEL=1` et `OLLAMA_MAX_LOADED_MODELS=1` limitent respectivement à une requête parallèle et un modèle chargé. Ces réglages sont ajoutés à `~/.bashrc`.

Après ouverture d'un nouveau terminal WSL (ou `source ~/.bashrc`), lancer le serveur dans un terminal :

```bash
ollama serve
```

Dans un second terminal, vérifier le serveur et le modèle déjà installé; ne pas retélécharger `gemma3:1b` :

```bash
curl http://localhost:11434/api/version
ollama list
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

## Étape 7 — Dashboard Streamlit

L'application lit `data/gold/benchmark.duckdb` en lecture seule. Elle ne lance pas de modèle, n'écrit pas dans Gold et ne charge pas les Parquet Silver. Les pages réutilisent les marts et les résultats enregistrés dans `statistics`; le détail des questions est limité à 1 000 lignes par requête pour préserver la mémoire WSL.

Les six pages sont : Vue d'ensemble, Comparaison des modèles, Prompt engineering, Analyse statistique, Performance technique, et Exploration et diagnostic. Les benchmarks complets restent séparés des 2 000 lignes expérimentales. Les runs statistiques de référence sont sélectionnés par leur identifiant, sans addition des historiques append-only. Le diagnostic JSON est secondaire, sans attribution d'un score diagnostique par réponse.

Streamlit et Plotly sont inclus dans `requirements.txt`. Après installation ou mise à jour de l'environnement :

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
streamlit run dashboard/app.py
```

L'accueil regroupe les KPI, les comparaisons de modèles et de prompts, la heatmap des catégories, les distributions de latence, la synthèse statistique et le diagnostic JSON. Les pages détaillées conservent leurs filtres et leurs exportations CSV. Le thème bleu nuit utilise des accents bleu, violet, turquoise et ambre; le cache mémoire dure 90 secondes (64 résultats maximum) et s'invalide lorsque la base DuckDB change. La vue d'exploration limite chaque requête à 1 000 lignes. Les détails et réserves sont dans [`documentation/SPECIFICATIONS/DASHBOARD.md`](documentation/SPECIFICATIONS/DASHBOARD.md).

La comparaison des modèles inclut l'analyse de position : lettres A–D choisies, position de la bonne réponse, accuracy stricte par position, filtres QCM/vrai-faux et formats invalides. Les quatre stratégies expérimentales sont affichées dans leur propre périmètre. Les boxplots de latence conservent les valeurs extrêmes et proposent une échelle logarithmique. Les positions sont retrouvées depuis les prompts enregistrés et recoupées avec les métadonnées d'ordre des choix expérimentales.

## Reproduction finale depuis un clone neuf

Cette procédure reconstruit Silver OBT, Gold et les analyses statistiques sans lancer de benchmark ni appeler une API. Elle utilise le paquet local de transfert `obt-reconstruction-v1.zip`, qui contient les deux CSV Bronze, un manifeste, leurs sommes SHA-256 et une notice de données. Le paquet est conservé hors du dépôt et ne doit pas être publié tant que les conditions du serveur d'inférence du professeur ne sont pas établies.

Pour recréer ce paquet depuis les deux CSV Bronze disponibles, lancer `python src/build_obt_distribution.py`. Le script écrit par défaut sous `~/backups/trivial-pursuit-benchmark/data/local_distribution/`, sans créer de dossier dans `data/`; le dossier de sortie peut être remplacé avec `OBT_DISTRIBUTION_DIR`.

Après clonage et installation des dépendances, récupérer l'archive de transfert dans un dossier de sauvegarde hors du dépôt, puis contrôler et extraire ses entrées Bronze :

```bash
OBT_ARCHIVE="$HOME/backups/trivial-pursuit-benchmark/data/local_distribution/obt-reconstruction-v1.zip"
python - "$OBT_ARCHIVE" <<'PY'
from pathlib import Path
import shutil
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1]) as archive:
    if archive.testzip() is not None:
        raise SystemExit("Archive ZIP endommagée")
    for name in ("data/bronze/questions_raw.csv", "data/bronze/answers.csv"):
        target = Path(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(name) as source, target.open("wb") as destination:
            shutil.copyfileobj(source, destination)
    Path("/tmp/obt-SHA256SUMS").write_bytes(archive.read("SHA256SUMS"))
PY
sha256sum -c /tmp/obt-SHA256SUMS
```

Construire l'OBT et Gold :

```bash
source .venv/bin/activate
python src/build_silver_obt.py
mkdir -p data/gold
dbt build --project-dir dbt_project --profiles-dir dbt_project --vars '{"enable_experimental_models": true}'
```

Pour un Gold neuf, créer les trois runs de référence. Si les runs sont déjà présents, ne pas les recalculer; le dashboard sélectionne ces identifiants précis :

```bash
python src/statistical_analysis.py --analysis-id final-complete-v2-20261125 --scope complete
python src/statistical_analysis.py --analysis-id prompt-study-500-final-20261125 --scope experiment --experiment-id prompt-study-500-v1
python src/statistical_analysis.py --analysis-id prompt-study-json-diagnostic-v2-20261125 --scope experiment --experiment-id prompt-study-500-v1
```

Lancer l'interface sans API :

```bash
streamlit run dashboard/app.py
```

## État de la livraison des données

OpenTDB indique que ses données API sont publiées sous CC BY-SA 4.0; l'attribution OpenTDB est conservée ci-dessus et dans le paquet de reconstruction. Les conditions publiées de Gemma 3 indiquent que Google ne revendique pas les sorties, sous la responsabilité de l'utilisateur. Ces licences ne règlent pas à elles seules les conditions du serveur d'inférence du professeur : faute de termes du service ou d'autorisation écrite identifiés, l'OBT et l'archive qui contiennent ces réponses restent locales et ignorées par Git. Toute publication du paquet doit attendre la vérification des droits du service.

Le collecteur a observé l'épuisement du jeton après avoir conservé 5 299 questions uniques sur 24 catégories (4 510 QCM et 789 vrai/faux). Les compteurs historiques OpenTDB affichés au début et à la fin n'ont pas été archivés. Le projet ne prétend donc pas que ces 5 299 questions représentent le catalogue complet.
