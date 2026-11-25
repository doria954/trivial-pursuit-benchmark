# Architecture technique

État décrit le **26 novembre 2026**. Les éléments réalisés sont distingués des éléments encore prévus.

## Vue d'ensemble

Le projet collecte des questions, les nettoie, puis mesure les réponses de modèles locaux et distants. Les couches Bronze, Silver et Gold séparent les données brutes, les données préparées et les tables d'analyse.

```mermaid
flowchart LR
    OTDB[Open Trivia Database] --> COL[Collecte Python]
    COL --> BR[Bronze : CSV]
    BR --> CLEAN[Nettoyage Python]
    CLEAN --> SI[Silver : Parquet ZSTD]
    SI --> BENCH[Benchmark Python]
    BENCH --> LOCAL[Ollama : gemma3:1b]
    BENCH --> REMOTE[Proxy OpenAI-compatible : LM Studio / Gemma-4-12b]
    LOCAL --> LRES[ai_responses.parquet]
    REMOTE --> RRES[remote_responses / un fichier par modèle et prompt]
    SI --> SNAP[Photographies cohérentes]
    LRES --> SNAP
    RRES --> SNAP
    SNAP --> SRC[Sources dbt]
    SRC --> STG[Staging]
    STG --> INT[Intermediate]
    INT --> MARTS[Marts]
    MARTS --> GOLD[data/gold/benchmark.duckdb]
    GOLD --> STATS[statistics / analyses append-only]
    SI --> DESIGN[Échantillon stratifié 500]
    DESIGN --> EXPRUN[Runner expérimental distant]
    EXPRUN --> EXPRES[Silver experiments / un fichier par prompt]
    EXPRES --> EXPSNAP[Photographie expérimentale]
    EXPSNAP --> EXPSTG[Staging expérimental désactivé par défaut]
    EXPSTG --> EXPINT[Intermediate expérimental]
    EXPINT --> EXPMART[Marts expérimentaux]
    EXPMART --> GOLD
    GOLD --> DASH[Dashboard Streamlit / lecture seule]
```

L'application Streamlit multipage est présente dans `dashboard/`. Elle lit Gold en lecture seule et ne lance aucun modèle. Le pipeline Bronze → Silver et les transformations Gold restent en amont de l'interface.

## Couches de données

### Bronze

- Source : Open Trivia Database (OpenTDB), API HTTP.
- Fichier : `data/bronze/questions_raw.csv`.
- Les champs reçus sont conservés en CSV; le collecteur enregistre progressivement les lots et son état de reprise.
- Cette couche n'est pas modifiée par dbt.

### Silver

- Questions nettoyées : `data/silver/questions_clean.parquet`, compressées en ZSTD, 5 299 questions.
- Couverture du corpus conservé : 24 catégories, 4 510 QCM et 789 questions vrai/faux. Il s'agit des questions collectées pour le projet; les preuves conservées ne permettent pas d'affirmer que le catalogue OpenTDB entier a été couvert.
- Réponses locales : `data/silver/ai_responses.parquet`.
- Réponses distantes : `data/silver/remote_responses/`, un fichier distinct par modèle et prompt. Les fichiers `.before-*` sont des sauvegardes historiques et ne sont pas analysés.
- Le benchmark écrit ses réponses progressivement et remplace le Parquet de manière atomique. dbt ne lit donc pas directement ces fichiers susceptibles d'être réécrits.

Le fichier de réponses Gemma 3 est produit localement avec Ollama. Les conditions Gemma 3 indiquent que Google ne revendique pas les sorties, sous responsabilité de l'utilisateur; ce fichier est suivi par Git avec l'attribution CC BY-SA 4.0 pour les questions OpenTDB conservées dans les prompts. Les cinq autres Parquet de réponses proviennent du serveur d'inférence fourni par le professeur. Ses conditions ne sont pas documentées dans le dépôt et aucune autorisation écrite de redistribution n'a été retrouvée : ces cinq fichiers restent ignorés par Git. Le paquet `data/local_distribution/silver-reconstruction-v1.zip` contient localement les sept Parquet nécessaires à Gold et aux analyses; il est ignoré par Git et doit être transféré séparément. Un manifeste SHA-256 permet de contrôler son contenu. Un clone Git seul ne suffit donc pas à reconstruire les résultats finaux.

### Photographies de sources

`dbt_project/scripts/snapshot_sources.py` copie les Parquet Silver dans `data/gold/source_snapshots/`, calcule leurs empreintes SHA-256 et publie chaque fichier par remplacement atomique. Les sources dbt lisent exclusivement ces copies. Le script recherche les fichiers distants courants et exclut explicitement les sauvegardes `.before-*`.

Cette photographie donne à `dbt build` un ensemble stable sans lire un Parquet pendant son remplacement. Les benchmarks Gemma 3 et Gemma 4 sont terminés; la photographie actuelle inclut leurs 5 299 réponses chacune et les résultats des quatre stratégies expérimentales. Lors d'une prochaine reconstruction, refaire la photographie avant `dbt build`.

### Expériences de prompt

`src/experiment_design.py` choisit 500 identifiants dans `questions_clean.parquet` selon les strates catégorie × difficulté × type. Il écrit un Parquet limité aux identifiants et métadonnées d'échantillonnage, ainsi qu'un manifeste avec la graine, les effectifs, les poids et l'empreinte SHA-256 du Silver source. Les questions et leurs réponses attendues ne sont pas copiées dans ce fichier de sélection.

`src/experimental_benchmark.py` est un runner distant séparé, limité à `Gemma-4-12b` et à une ou deux requêtes simultanées. Un verrou par expérience empêche de lancer deux stratégies en même temps et de dépasser le plafond global. Il reprend le mélange historique de `letter_choice_v1` pour toutes les stratégies. Les résultats sont écrits dans `data/silver/experiments/<experiment_id>/results/Gemma-4-12b/`, distincts des réponses historiques. Chaque réponse est sauvegardée atomiquement; les erreurs sont reprises à la relance.

Le runner conserve les paramètres demandés, le texte du prompt, l'ordre de choix, la réponse brute et interprétée, les validations distinctes du format et de la lettre, l'exactitude, les tokens disponibles, l'état des métadonnées de thinking et l'horodatage. Une réponse sans métadonnée de raisonnement, ou avec un nombre non nul, n'est pas admissible à l'analyse confirmatoire.

Les modèles expérimentaux dbt sont dans `models/experimental/` et restent désactivés par défaut. Ils lisent une photographie des résultats expérimentaux et sont activés explicitement avec `enable_experimental_models`. Les 11 modèles du benchmark complet continuent à lire leurs propres sources et ne comptent pas les 500 questions une seconde fois.

## Gold : DuckDB et dbt

- Base persistante : `data/gold/benchmark.duckdb`.
- Projet reproductible : `dbt_project/`.
- Profil DuckDB : chemin relatif au projet, un seul thread et limite mémoire de 1 Gio.
- Les sources externes Parquet sont déclarées dans `models/sources.yml`, puis exposées par les modèles de staging.
- Les modèles sont des tables DuckDB, pour figer la photographie analysée et limiter les lectures répétées des fichiers.
- Les schémas produits sont `staging`, `intermediate` et `marts`.

Lignage principal :

```text
sources Parquet → stg_questions / stg_ai_responses
                → int_benchmark_results
                  int_answer_position
                → mart_global_performance
                  mart_category_performance
                  mart_difficulty_performance
                  mart_question_type
                  mart_model_performance
                  mart_prompt_performance
                  mart_response_time
                  mart_answer_quality
                  mart_answer_position_performance
```

`int_benchmark_results` joint les questions et les réponses avec `question_id`. Sa granularité est une question, un modèle et un prompt. Une question sans réponse n'est pas transformée en mauvaise réponse : elle n'a pas de ligne dans l'intermediate, tandis que les marts calculent la couverture sur le total de questions Silver. Les réponses sont classées comme correctes, incorrectes, hors format ou en erreur technique.

`mart_model_performance` fournit aussi une mesure de comparaison sur les questions communes terminées par les modèles du prompt. Les écarts de latence doivent être interprétés avec le runtime, la machine, le réseau et le niveau de concurrence : ils ne sont pas attribuables au seul modèle.

`int_answer_position` retrouve la position correcte dans le bloc `Options:` du prompt enregistré. Il conserve les réponses brutes et marque séparément les lettres interprétables selon la validation stricte existante. Pour les 10 598 lignes principales et les 2 000 lignes expérimentales, le texte contient 2 ou 4 options et une seule correspond à la bonne réponse; les 2 000 ordres expérimentaux concordent aussi avec `choice_order`. `mart_answer_position_performance` expose les comptes et accuracies strictes par position, modèle ou stratégie, catégorie, difficulté et type, les formats invalides, les fréquences A–D, ainsi que les accuracies brutes/pondérées et leurs baselines calculées sur les mêmes observations.

Les marts par catégorie, difficulté et type exposent `random_baseline_accuracy` et `accuracy_minus_random_baseline`. La baseline est la moyenne de `1/k` parmi les réponses terminées du groupe, avec le nombre réel d'options. Ce repère descriptif n'est pas un test d'hypothèse contre le hasard.

Les marts expérimentaux séparent l'accuracy brute observée de l'accuracy pondérée, et calculent P50, P95 et P99 des latences. `src/statistical_analysis.py` lit les modèles Gold sans les modifier et écrit les résultats dans le schéma `statistics` de la même base DuckDB. Pour `structured_json_v1`, il ajoute un diagnostic secondaire des réponses brutes récupérables et des comparaisons appariées distinctes; les colonnes de score historiques ne sont jamais modifiées. Les runs portent un identifiant unique et sont conservés en ajout; les résultats antérieurs ne sont pas écrasés. Les méthodes et réserves sont décrites dans `documentation/DECISIONS.md`.

La validation finale du **26 novembre 2026** couvre sept fichiers de photographie inchangés (10 598 réponses principales et 2 000 réponses expérimentales). `dbt build` a réussi avec **17 modèles et 79 tests** : les 11 modèles et 45 tests historiques sont préservés, les quatre modèles expérimentaux et 23 tests sont maintenus, et deux modèles/11 tests ajoutent l'analyse de position. Les tables `statistics` ne sont pas gérées par dbt; avant et après le build, leurs 7 runs, 613 mesures, 45 tests statistiques et le run `prompt-study-json-diagnostic-v2-20261125` sont restés présents. Voir [`GOLD_INVENTORY.md`](GOLD_INVENTORY.md) pour les volumes et colonnes exposés au dashboard.

Le tableau de bord local a besoin de `data/gold/benchmark.duckdb`, des fichiers de résultats Silver et des sept Parquet photographiés. Ces résultats de modèles et la base DuckDB sont des artefacts locaux ignorés par Git; un clone seul contient le code et les fichiers OpenTDB validés, pas les réponses d'inférence qui ont produit les métriques finales. La reconstruction exacte requiert donc de récupérer localement les Parquet de réponses déjà validés; elle ne nécessite aucun appel API une fois ces fichiers disponibles. Le README décrit l'extraction et la vérification du paquet, les commandes de photographie/dbt, les runs statistiques de référence et le lancement des deux modes du dashboard.

## Inférence et reproductibilité

- Le fournisseur local est Ollama, avec `gemma3:1b` déjà installé.
- Le fournisseur distant passe par l'API compatible OpenAI du proxy, avec runtime LM Studio et modèle `Gemma-4-12b`.
- Le prompt `letter_choice_v1` demande une lettre sans explication. Les choix sont mélangés de façon déterministe à partir de la question et du prompt; la réponse attendue n'est pas envoyée au modèle.
- La température est nulle. Le thinking distant est désactivé par `reasoning_effort=none` et `chat_template_kwargs.enable_thinking=false`.
- Les résultats locaux et distants restent dans des fichiers séparés. Les clés de reprise comprennent `question_id`, `model_name` et `prompt_id`.
- Chaque réponse terminée est sauvegardée progressivement; à la reprise, les réponses réussies ne sont pas répétées et les erreurs peuvent être réessayées.

## Technologies et contraintes

| Domaine | Technologie ou format | État |
| --- | --- | --- |
| Collecte et traitement | Python, requests, pandas | En place |
| Bronze | CSV | En place |
| Silver | Parquet ZSTD | En place |
| Inférence locale | Ollama, gemma3:1b | Benchmark terminé sur 5 299 questions |
| Inférence distante | Proxy OpenAI-compatible, LM Studio, Gemma-4-12b | Benchmark terminé |
| Entrepôt | DuckDB | En place dans `data/gold/benchmark.duckdb` |
| Transformations | dbt-duckdb, staging → intermediate → marts | En place |
| Échantillonnage expérimental | Python, stratification reproductible | 500 questions tirées; quatre stratégies terminées |
| Prompts expérimentaux | zero-shot, few-shot, expert, JSON | Quatre Parquet de résultats présents et intégrés à Gold |
| Analyses statistiques | Python, SciPy, Statsmodels, DuckDB | Analyses finales complètes dans le schéma `statistics` |
| Visualisation | Streamlit, Plotly | Application multipage en place; revue visuelle WSL à faire |

Le dashboard s'exécute depuis la racine avec `streamlit run dashboard/app.py`. Il comprend un point d'entrée, six pages sous `dashboard/pages/`, des accès DuckDB en lecture seule et mis en cache dans `dashboard/lib/`, ainsi qu'un thème local dans `.streamlit/config.toml`. Les détails des pages et les limites d'affichage sont dans `documentation/SPECIFICATIONS/DASHBOARD.md`.

Le projet fonctionne sous Debian WSL avec une mémoire disponible limitée à 3,7 Gio. Les modèles locaux déjà installés ne doivent pas être retéléchargés sans demande explicite.
