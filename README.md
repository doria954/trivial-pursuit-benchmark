# Trivial Pursuit – AI Benchmark

Projet académique finalisé de Mastère Big Data & IA : pipeline de Data Engineering et comparaison de modèles d'IA sur un corpus de 5 299 questions OpenTDB.

Les questions sont fournies par [Open Trivia Database (OpenTDB)](https://opentdb.com/), une base communautaire gratuite. Les données OpenTDB sont publiées sous licence [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/). Toute redistribution doit conserver l'attribution et respecter le partage à l'identique prévu par cette licence.

Le dépôt versionne les 5 299 questions validées dans `data/bronze/questions_raw.csv` et les 5 299 questions nettoyées dans `data/silver/questions_clean.parquet` (compression ZSTD). Le corpus conservé comprend 24 catégories, 4 510 QCM et 789 questions vrai/faux. Le jeton de collecte a été épuisé, mais les compteurs globaux OpenTDB annoncés avant et après n'ont pas été archivés : ce périmètre ne permet pas de revendiquer l'exhaustivité du catalogue. Attribution : Open Trivia Database (OpenTDB), https://opentdb.com/. Licence des données API : [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Les fichiers locaux de reprise, qui peuvent contenir un jeton de session, restent exclus du dépôt.

Les réponses d'inférence Silver, les photographies Gold et `data/gold/benchmark.duckdb` restent des artefacts locaux ignorés par Git, sauf le Parquet Gemma 3 généré localement qui est distribué avec attribution. Les conditions de redistribution des cinq sorties produites via le serveur d'inférence fourni par le professeur ne sont pas documentées dans le dépôt; elles ne sont donc pas publiées. Un paquet local de reconstruction permet de transférer ces cinq Parquet et de vérifier leurs empreintes. Un clone seul ne peut pas afficher ni reconstruire les résultats complets. Une fois le paquet disponible, Gold, les statistiques et le dashboard sont reproductibles sans clé ni appel API.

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
├── silver/   # Données nettoyées et normalisées
└── gold/     # Base DuckDB et photographies des sources pour dbt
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

Le collecteur respecte le délai demandé entre les appels OpenTDB et enregistre progressivement les données dans `data/bronze/questions_raw.csv`. Son état local de reprise et son journal de lot sont conservés dans `data/bronze/collection_state.json` et `data/bronze/collection_pending.json`; ces fichiers locaux, qui peuvent contenir un jeton de session, sont ignorés par Git.

## Étape 2 — Silver

Nettoyer les questions Bronze et produire le fichier Parquet compressé en ZSTD :

```bash
python src/clean_questions.py
```

Le script décode les entités HTML, normalise les textes et les catégories/types/difficultés, convertit `incorrect_answers` en liste, ajoute un `question_id` reproductible et signale les anomalies sans supprimer de lignes. Le résultat est écrit dans `data/silver/questions_clean.parquet`.

## Étape 3 — Enrichissement IA

`src/benchmark.py` lit les questions Silver et interroge un modèle. Le prompt anglais est centralisé dans `src/prompts.py`. Les choix sont mélangés de manière reproductible à partir de `question_id` et de l'identifiant du prompt; la réponse attendue n'est jamais incluse dans le prompt. La température est à 0. Ollama garde sa limite de 8 tokens; les appels au proxy envoient une limite de 64 tokens, `reasoning_effort=none` et `chat_template_kwargs.enable_thinking=false`.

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

Le fournisseur par défaut reste Ollama : `python src/benchmark.py --model gemma3:1b --prompt letter_choice_v1 --questions 10` conserve le comportement local. Les résultats locaux restent dans `data/silver/ai_responses.parquet`. Chaque couple modèle distant/prompt a son propre fichier dans `data/silver/remote_responses/`, avec sauvegarde progressive et reprise à la relance. L'option `--retry-invalid` ne relance que les résultats invalides déjà présents. Les résultats distants ne modifient donc pas le Parquet local ni ceux d'un autre modèle. Pour traiter les 5 299 questions, il suffit d'omettre `--questions`; ne lancez cette commande complète qu'après accord de l'équipe.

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

Les résultats sont enregistrés dans `data/silver/ai_responses.parquet`, par points de contrôle atomiques tous les dix appels. Une interruption sauvegarde aussi les réponses terminées. Relancer la même commande reprend les questions restantes sans répéter les évaluations réussies. Les erreurs techniques sont enregistrées séparément puis arrêtent le traitement; après correction, la relance réessaie la question en erreur. Les réponses mal formées restent des réponses évaluées, avec `format_valid` à `false`.

## Étape 4 — Gold avec DuckDB et dbt

DuckDB conserve les tables analytiques dans `data/gold/benchmark.duckdb`. dbt lit les fichiers Silver via des copies cohérentes enregistrées dans `data/gold/source_snapshots/`; il n'écrit pas dans Bronze ni Silver. Le script de photographie exclut les sauvegardes distantes `.before-*`. La limite mémoire DuckDB est de 1 Gio et dbt utilise un thread.

Depuis la racine, activer `.venv`, créer ou actualiser les copies des Parquet, puis construire les modèles et lancer leurs tests essentiels en une seule commande :

```bash
source .venv/bin/activate
python dbt_project/scripts/snapshot_sources.py
dbt build --project-dir dbt_project --profiles-dir dbt_project
```

Le lignage dbt est `sources → staging → intermediate → marts`. Les marts incluent `mart_global_performance`, `mart_category_performance`, `mart_difficulty_performance`, `mart_question_type`, `mart_model_performance`, `mart_prompt_performance`, `mart_response_time`, `mart_answer_quality` et `mart_answer_position_performance`. `int_answer_position` reconstruit les lettres et positions depuis les prompts conservés. Les marts dimensionnels exposent aussi la baseline `1/k` et son delta.

Les benchmarks Gemma 3 et Gemma 4 sont terminés. Les Parquet Silver contiennent chacun 5 299 questions uniques et sans erreur technique. La comparaison des marts porte donc sur les mêmes questions; les temps restent conditionnés par le matériel, le runtime, le réseau et la concurrence. La photographie Gold a été reconstruite après la fin de Gemma 3.

La validation définitive de Gold porte sur **12 598 évaluations** : 10 598 pour les deux benchmarks principaux (5 299 par modèle) et 2 000 pour les quatre stratégies (500 chacune). Les deux périmètres restent séparés dans dbt; les lignes expérimentales ne sont pas ajoutées aux scores du benchmark complet. La dernière photographie comporte sept sources et ses empreintes correspondent aux fichiers Silver. Le dernier `dbt build` a validé **17 modèles et 79 tests** (11 modèles/45 tests historiques, 4 expérimentaux/23 tests et 2 de position/11 tests), sans échec. L'inventaire des tables, colonnes, volumes et usages prévus dans Streamlit est dans [`documentation/GOLD_INVENTORY.md`](documentation/GOLD_INVENTORY.md).

| Modèle | Bonnes réponses / 5 299 | Accuracy | Format valide | Latence moyenne | Erreurs techniques |
| --- | ---: | ---: | ---: | ---: | ---: |
| `gemma3:1b` (Ollama local) | 2 207 | 41,65 % | 100 % | 3,50 s | 0 |
| `Gemma-4-12b` (LM Studio distant) | 3 771 | 71,16 % | 99,64 % | 1,54 s | 0 |

Les 19 réponses Gemma 4 hors format restent comptées comme incorrectes; elles ne sont pas des erreurs techniques.

La base, les photographies, les journaux, les cinq réponses distantes et les sorties dbt sont des artefacts locaux ignorés par Git. Le Parquet Gemma 3 local est inclus dans le dépôt; un clone ne peut toutefois pas afficher ou reconstruire les résultats complets sans les cinq autres Parquet validés. Une fois les Parquet de résultats présents localement, la reconstruction Gold ne nécessite aucun appel API. Les détails de métriques et l'avancement sont dans `documentation/CURRENT.md` et les choix sont consignés dans `documentation/DECISIONS.md`.

## Étape 5 — Expérience de prompt sur 500 questions

L'échantillon reproductible préparé se trouve dans `data/silver/experiments/prompt-study-500-v1/`. Il a été tiré de `questions_clean.parquet` avec la graine `20261125`, sur les strates catégorie × difficulté × type. Le manifeste conserve l'empreinte du Silver source, les effectifs et les poids. Pour recréer le même fichier, la source doit garder la même empreinte et le même `experiment_id` :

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

Les quatre fichiers de résultats expérimentaux existent déjà et contiennent chacun 500 réponses complètes sur le même échantillon. Les analyses confirmatoires sont terminées. Pour reconstruire Gold depuis les sources Silver, photographier les résultats expérimentaux puis activer les modèles dbt supplémentaires. Sans cette option, les modèles expérimentaux restent désactivés :

```bash
python dbt_project/scripts/snapshot_sources.py --experiment-id prompt-study-500-v1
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
python dbt_project/scripts/snapshot_sources.py --experiment-id prompt-study-500-v1
dbt build --project-dir dbt_project --profiles-dir dbt_project --vars '{"enable_experimental_models": true}'
python src/statistical_analysis.py --analysis-id IDENTIFIANT_UNIQUE --scope complete
python src/statistical_analysis.py --analysis-id IDENTIFIANT_UNIQUE --scope experiment --experiment-id prompt-study-500-v1
```

Remplacer chaque `IDENTIFIANT_UNIQUE` par une valeur distincte à chaque lancement. Les sorties sont dans `statistics.analysis_runs`, `statistics.descriptive_metrics`, `statistics.inferential_tests` et `statistics.exclusion_counts`. Les runs de référence sont `final-complete-v2-20261125`, `prompt-study-500-final-20261125` et `prompt-study-json-diagnostic-v2-20261125`.

Les analyses sont append-only : choisir un nouvel `analysis_id` à chaque reconstruction afin de conserver les runs antérieurs. La reproductibilité du run `prompt-study-json-diagnostic-v2-20261125` a été vérifiée à partir de Gold : 120 métriques et 11 tests reproduits sans différence. L'inventaire et le statut de validation des tables sont détaillés dans [`documentation/GOLD_INVENTORY.md`](documentation/GOLD_INVENTORY.md).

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

Cette procédure reconstruit Gold et les trois runs statistiques attendus par le dashboard, sans lancer de benchmark ni appeler une API. Elle nécessite les sept Parquet Silver définitifs. Le fichier `data/local_distribution/silver-reconstruction-v1.zip` est préparé dans l'environnement de livraison, mais est volontairement ignoré par Git car il contient les cinq sorties du serveur du professeur dont la redistribution n'est pas autorisée de façon vérifiable. Il faut obtenir ces cinq fichiers par transfert local autorisé (par exemple auprès de l'équipe du projet); le dépôt GitHub fournit déjà les questions et la réponse Gemma 3 locale, mais pas les cinq réponses distantes.

Le paquet contient les questions nettoyées et les six Parquet de réponses Gemma 3, Gemma 4 et des quatre stratégies. Il fait 2 171 137 octets. L'archive inclut `MANIFEST.json`, `SHA256SUMS` et `DATA_NOTICE.txt`. L'attribution OpenTDB est incluse. Les termes du service d'inférence du professeur doivent être vérifiés avant toute redistribution publique des cinq réponses distantes.

### 1. Installer le projet et récupérer Silver

```bash
git clone https://github.com/doria954/trivial-pursuit-benchmark.git
cd trivial-pursuit-benchmark
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
mkdir -p data/local_distribution
```

Transférer l'archive autorisée `silver-reconstruction-v1.zip` dans `data/local_distribution/`, puis valider son empreinte avant extraction :

```bash
sha256sum data/local_distribution/silver-reconstruction-v1.zip
# Empreinte attendue : fe52d5477f917995ec5dde6478d24ece0c903193e0a91be0533ddd6b55dd6f2d
python -m zipfile -e data/local_distribution/silver-reconstruction-v1.zip .
sha256sum -c data/local_distribution/SHA256SUMS
```

L'extraction place les sept fichiers à leurs chemins `data/silver/...`. Les empreintes du manifeste contrôlent à la fois les tailles et les octets. Ne pas extraire de paquet non autorisé ni ajouter les réponses à Git.

### 2. Photographier les sources et reconstruire Gold

Depuis la racine du dépôt, après activation de `.venv` :

```bash
python dbt_project/scripts/snapshot_sources.py --experiment-id prompt-study-500-v1
dbt build --project-dir dbt_project --profiles-dir dbt_project --vars '{"enable_experimental_models": true}'
```

Le build utilise le lignage `sources → staging → intermediate → marts`. Sur les sources définitives contrôlées le 26 novembre 2026, le résultat validé était de **17 modèles et 79 tests réussis**. dbt ne modifie pas Silver. Les tables `statistics` sont hors gestion dbt et ne sont pas supprimées par ce build.

### 3. Calculer les analyses statistiques de référence

Sur une base neuve, créer exactement les trois runs auxquels le dashboard se réfère :

```bash
python src/statistical_analysis.py --analysis-id final-complete-v2-20261125 --scope complete
python src/statistical_analysis.py --analysis-id prompt-study-500-final-20261125 --scope experiment --experiment-id prompt-study-500-v1
python src/statistical_analysis.py --analysis-id prompt-study-json-diagnostic-v2-20261125 --scope experiment --experiment-id prompt-study-500-v1
```

Les analyses s'ajoutent dans `statistics` et ne modifient aucune réponse. Elles sont déterministes pour une photographie Gold identique. Elles refusent la réutilisation d'un identifiant déjà présent, afin de préserver l'historique.

**Base déjà munie de runs :** avant de lancer ces commandes, vérifier leur présence dans `statistics.analysis_runs`. Si les trois identifiants attendus existent, ne rien recalculer : le dashboard sélectionne ces runs précis. Si un seul est absent, exécuter uniquement sa commande correspondante. Si un identifiant existe pour des données différentes, ne pas l'écraser; conserver les données historiques et demander une décision avant de changer le run de référence dans le dashboard. Les photographies et dbt peuvent être reconstruits indépendamment des runs statistiques, mais comparer la photographie avec `scope_metadata_json` avant de présenter ces analyses comme cohérentes.

### 4. Lancer le dashboard sans API

```bash
streamlit run dashboard/single_page.py  # synthèse analytique monopage
streamlit run dashboard/app.py          # application complète à six pages
```

Les commandes sont alternatives; chaque application lit `data/gold/benchmark.duckdb` en lecture seule. Aucun Ollama, jeton, modèle, benchmark ou appel réseau n'est nécessaire.

## État de la livraison des données

OpenTDB indique que ses données API sont publiées sous CC BY-SA 4.0; l'attribution OpenTDB est conservée ci-dessus et dans le paquet de reconstruction. Pour les modèles, les conditions publiées de Gemma 3 indiquent que Google ne revendique pas les sorties, tout en laissant à l'utilisateur la responsabilité de leur usage. Le Parquet Gemma 3 a été produit localement et est suivi avec l'attribution OpenTDB. Gemma 4 est distribué sous licence Apache 2.0. Ces licences ne règlent pas à elles seules les conditions du serveur d'inférence du professeur : faute de termes du service ou d'autorisation écrite identifiés, ses cinq Parquet de réponses restent locaux. La redistribution des cinq fichiers issus du serveur est le blocage de distribution identifié.

Le collecteur a observé l'épuisement du jeton après avoir conservé 5 299 questions uniques sur 24 catégories (4 510 QCM et 789 vrai/faux). Les compteurs historiques OpenTDB affichés au début et à la fin n'ont pas été archivés. Le projet ne prétend donc pas que ces 5 299 questions représentent le catalogue complet.
