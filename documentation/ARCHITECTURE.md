# Architecture technique

État décrit le **26 novembre 2026**. Les éléments réalisés sont distingués des éléments encore prévus.

## Vue d'ensemble

Le projet collecte des questions, les nettoie, puis mesure les réponses de modèles locaux et distants. Les couches Bronze, Silver et Gold séparent les données brutes, les données préparées et les tables d'analyse.

```mermaid
flowchart LR
    OTDB[Open Trivia Database] --> COL[Collecte Python]
    COL --> QBR[Bronze : questions_raw.csv]
    HIST[Réponses historiques conservées] --> ABR[Bronze : answers.csv]
    QBR --> OBT[Construction Python de l'OBT]
    ABR --> OBT
    OBT --> SI[Silver : answers.parquet ZSTD]
    SI --> SRC[Source dbt unique]
    SRC --> STG[Staging]
    STG --> INT[Intermediate]
    INT --> MARTS[Marts]
    MARTS --> GOLD[data/gold/benchmark.duckdb]
    GOLD --> STATS[statistics / analyses append-only]
    SI --> DESIGN[Échantillon stratifié 500]
    DESIGN --> EXP[Expériences déjà intégrées dans l'OBT]
    EXP --> SRC
    GOLD --> DASH[Dashboard Streamlit / lecture seule]
```

L'application Streamlit multipage est présente dans `dashboard/`. Elle lit Gold en lecture seule et ne lance aucun modèle. Le pipeline Bronze → Silver et les transformations Gold restent en amont de l'interface.

## Couches de données

### Bronze

- Source : Open Trivia Database (OpenTDB), API HTTP.
- Fichier : `data/bronze/questions_raw.csv`.
- Les champs reçus sont conservés en CSV; le collecteur enregistre progressivement les lots et son état de reprise.
- Fichier reconstruit : `data/bronze/answers.csv`, créé par `src/build_bronze_answers.py` depuis les six Parquet de réponse historiques explicitement sélectionnés. Il contient 5 299 évaluations Gemma 3, 5 299 évaluations Gemma 4 du benchmark principal et 2 000 évaluations de `prompt-study-500-v1`.
- `answers.csv` reconstruit les champs déjà conservés dans les Parquet. Ce n'est pas une capture intégrale des requêtes et réponses HTTP originales : les enveloppes HTTP, en-têtes, identifiants de requête et champs qui n'ont pas été enregistrés à l'époque ne peuvent pas être reconstruits.
- Le script distingue `benchmark_principal` et `experimentation`, indique le fichier source de chaque ligne et écrit le CSV de façon atomique. Les colonnes historiques absentes ou sans valeur restent vides; aucune valeur n'est reconstituée par supposition. Les sauvegardes `*.before-*` et les copies de Gold sont exclues.
- Cette couche n'est pas modifiée par dbt.

### Silver

- OBT analytique unique : `data/silver/answers.parquet`, Parquet compressé en ZSTD, 12 598 lignes d'évaluation et 5 299 identifiants de question distincts.
- Couverture du corpus conservé : 24 catégories, 4 510 QCM et 789 questions vrai/faux. Il s'agit des questions collectées pour le projet; les preuves conservées ne permettent pas d'affirmer que le catalogue OpenTDB entier a été couvert.
- Chaque ligne OBT associe les six champs question nettoyés aux 35 champs de réponse Bronze. Les colonnes d'évaluation incluent le périmètre, la provenance, le prompt, la réponse brute, les validations, les latences, les tokens et les paramètres connus. Les champs non présents historiquement restent nulls.
- Les Parquet séparés des anciennes questions et réponses sont conservés hors du dépôt sous `/home/doria/backups/trivial-pursuit-benchmark/data/archive/pre-obt-20261126/`; ils ne sont plus des sources analytiques actives. L'échantillon et les manifestes expérimentaux restent des artefacts de conception, mais dbt et le dashboard lisent seulement l'OBT puis Gold.

Les sorties de Gemma 3 ont été produites localement avec Ollama; les autres viennent du serveur d'inférence fourni par le professeur. Les conditions de redistribution du serveur ne sont pas établies. L'OBT et l'archive de transfert restent ignorées par Git. Le paquet `obt-reconstruction-v1.zip`, conservé hors du dépôt sous `/home/doria/backups/trivial-pursuit-benchmark/data/local_distribution/`, contient les deux CSV Bronze avec manifeste et sommes SHA-256; il permet de reconstruire les résultats sans inférence et ne doit pas être publié sans vérification des droits.

### Construction de l'OBT

`src/build_silver_obt.py` nettoie `data/bronze/questions_raw.csv` avec les mêmes fonctions de normalisation et de génération de `question_id` que `src/clean_questions.py`, puis joint ces questions aux lignes de `data/bronze/answers.csv`. La jointure vérifie la clé `question_id` et sa cardinalité plusieurs évaluations vers une question. Le fichier est publié par remplacement atomique après contrôles des effectifs et du format.

Les avantages sont une source analytique unique, un lignage plus court et aucune jointure répétée des réponses avec les questions dans dbt. Les catégories, réponses attendues, strates, poids, ordre de choix et mesures statistiques restent accessibles ligne par ligne. La limite principale est la répétition des données question pour chaque modèle et prompt; le grain reste une évaluation, pas une question. Il faut donc dédupliquer par `question_id` pour compter le corpus. Les champs absents des historiques ne peuvent pas être recréés.

### Expériences de prompt

`src/experiment_design.py` choisit 500 identifiants dans les questions distinctes de l'OBT selon les strates catégorie × difficulté × type. Il écrit un Parquet limité aux identifiants et métadonnées d'échantillonnage, ainsi qu'un manifeste avec la graine, les effectifs, les poids et l'empreinte SHA-256 de l'OBT.

`src/experimental_benchmark.py` est un runner distant séparé, limité à `Gemma-4-12b` et à une ou deux requêtes simultanées. Un verrou par expérience empêche de lancer deux stratégies en même temps et de dépasser le plafond global. Il reprend le mélange historique de `letter_choice_v1` pour toutes les stratégies. Les résultats sont écrits dans `data/silver/experiments/<experiment_id>/results/Gemma-4-12b/`, distincts des réponses historiques. Chaque réponse est sauvegardée atomiquement; les erreurs sont reprises à la relance.

Le runner conserve les paramètres demandés, le texte du prompt, l'ordre de choix, la réponse brute et interprétée, les validations distinctes du format et de la lettre, l'exactitude, les tokens disponibles, l'état des métadonnées de thinking et l'horodatage. Une réponse sans métadonnée de raisonnement, ou avec un nombre non nul, n'est pas admissible à l'analyse confirmatoire.

Les modèles dbt sont rangés uniquement dans `models/staging/`, `models/intermediate/` et `models/marts/`. Les modèles expérimentaux sont placés dans le dossier correspondant à leur étape, portent des noms explicites et le tag `experimentation`; ils restent désactivés par défaut et sont activés avec `enable_experimental_models`. Ils lisent uniquement les lignes `experimentation` de l'OBT. Les modèles du benchmark principal portent le tag `benchmark_principal`; les analyses de position partagées portent les deux tags et exposent une colonne de périmètre. Les schémas Gold `experimental_staging`, `experimental_intermediate` et `experimental_marts` sont conservés pour ne pas modifier les consommateurs historiques. Les lignes expérimentales ne sont pas comptées dans les benchmarks principaux.

## Gold : DuckDB et dbt

- Base persistante : `data/gold/benchmark.duckdb`.
- Projet reproductible : `dbt_project/`.
- Profil DuckDB : chemin relatif au projet, un seul thread et limite mémoire de 1 Gio.
- La source Parquet unique est déclarée dans `models/sources.yml`, puis exposée par les modèles de staging.
- Les modèles sont des tables DuckDB, pour figer la photographie analysée et limiter les lectures répétées des fichiers.
- Les schémas produits sont `staging`, `intermediate` et `marts`.

Lignage principal :

```text
answers.parquet → stg_questions / stg_ai_responses / stg_experiment_responses
                → int_benchmark_results / int_experiment_results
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

Les staging filtrent les lignes OBT par périmètre et exposent les dimensions déjà dénormalisées. `int_benchmark_results` conserve une ligne par question, modèle et prompt; `int_experiment_results` conserve aussi la version du prompt. Aucune jointure réponse-question n'est nécessaire. Les tests relationnels vérifient encore que chaque évaluation pointe vers une question connue. Les réponses sont classées comme correctes, incorrectes, hors format ou en erreur technique.

`mart_model_performance` fournit aussi une mesure de comparaison sur les questions communes terminées par les modèles du prompt. Les écarts de latence doivent être interprétés avec le runtime, la machine, le réseau et le niveau de concurrence : ils ne sont pas attribuables au seul modèle.

`int_answer_position` retrouve la position correcte dans le bloc `Options:` du prompt enregistré. Il conserve les réponses brutes et marque séparément les lettres interprétables selon la validation stricte existante. Pour les 10 598 lignes principales et les 2 000 lignes expérimentales, le texte contient 2 ou 4 options et une seule correspond à la bonne réponse; les 2 000 ordres expérimentaux concordent aussi avec `choice_order`. `mart_answer_position_performance` expose les comptes et accuracies strictes par position, modèle ou stratégie, catégorie, difficulté et type, les formats invalides, les fréquences A–D, ainsi que les accuracies brutes/pondérées et leurs baselines calculées sur les mêmes observations.

Les marts par catégorie, difficulté et type exposent `random_baseline_accuracy` et `accuracy_minus_random_baseline`. La baseline est la moyenne de `1/k` parmi les réponses terminées du groupe, avec le nombre réel d'options. Ce repère descriptif n'est pas un test d'hypothèse contre le hasard.

Les marts expérimentaux séparent l'accuracy brute observée de l'accuracy pondérée, et calculent P50, P95 et P99 des latences. `src/statistical_analysis.py` lit les modèles Gold sans les modifier et écrit les résultats dans le schéma `statistics` de la même base DuckDB. Pour `structured_json_v1`, il ajoute un diagnostic secondaire des réponses brutes récupérables et des comparaisons appariées distinctes; les colonnes de score historiques ne sont jamais modifiées. Les runs portent un identifiant unique et sont conservés en ajout; les résultats antérieurs ne sont pas écrasés. Les méthodes et réserves sont décrites dans `documentation/DECISIONS.md`.

La validation de la refonte du **26 novembre 2026** porte sur l'OBT unique (12 598 évaluations). `dbt build` avec les modèles expérimentaux activés a réussi avec **17 modèles et 79 tests**. Les 7 runs, 613 mesures, 45 tests statistiques et le run `prompt-study-json-diagnostic-v2-20261125` sont conservés dans `statistics`; les modèles dbt ne réécrivent pas ces tables.

### Inventaire Gold vérifié

Les nombres ci-dessous sont ceux de la base validée le 26 novembre 2026. Les deux modèles principaux ont chacun 5 299 réponses; Gemma 3 compte **2 207 bonnes réponses sur 5 299** et Gemma 4 **3 771 sur 5 299**. Les quatre stratégies expérimentales ont 500 réponses chacune. Les lignes d'expériences ne sont pas ajoutées au score du benchmark principal.

| Schéma et table | Lignes | Champs et usage principaux |
| --- | ---: | --- |
| `staging.stg_questions` | 5 299 | Identifiant, catégorie, difficulté, type, question et réponses possibles |
| `staging.stg_ai_responses` | 10 598 | Réponses principales, fournisseur/runtime, exactitude, format, latence, tokens et erreur |
| `intermediate.int_benchmark_results` | 10 598 | Réponses principales avec statut d'évaluation et indicateurs booléens |
| `intermediate.int_answer_position` | 12 598 | Position correcte, lettre strictement valide, nombre de choix et périmètre |
| `experimental_staging.stg_experiment_responses` | 2 000 | Strates, poids, ordre des choix, prompts, réponses et métadonnées expérimentales |
| `experimental_intermediate.int_experiment_results` | 2 000 | Résultats expérimentaux et statut d'évaluation |
| `marts.mart_global_performance`, `mart_model_performance`, `mart_prompt_performance` | 2 chacune | Scores, conformité du format, couverture, erreurs et comparaison sur questions communes |
| `marts.mart_category_performance` | 48 | Indicateurs par modèle, prompt et catégorie; baseline `1/k` |
| `marts.mart_difficulty_performance` | 6 | Indicateurs par modèle, prompt et difficulté; baseline `1/k` |
| `marts.mart_question_type` | 4 | Indicateurs QCM/vrai-faux et baseline `1/k` |
| `marts.mart_response_time` | 2 | Nombre de durées, moyenne, médiane et P95 |
| `marts.mart_answer_quality` | 5 | Effectifs et parts par statut de réponse |
| `marts.mart_answer_position_performance` | 1 964 | Scores par position, périmètre, modèle/stratégie, catégorie, difficulté et type; fréquences A–D et baselines brutes/pondérées |
| `experimental_marts.mart_experiment_prompt_performance` | 4 | Scores bruts et pondérés, couverture admissible et baseline |
| `experimental_marts.mart_experiment_response_time` | 4 | Effectifs et latences moyenne, P50, P95 et P99 |
| `statistics.analysis_runs` | 7 | Identifiants, périmètres, dates et statut provisoire des runs |
| `statistics.descriptive_metrics` | 613 | Mesures, numérateurs/dénominateurs, méthodes et intervalles |
| `statistics.inferential_tests` | 45 | Tests appariés, p-values brutes/corrigées et tailles d'effet |
| `statistics.exclusion_counts` | 33 | Exclusions avec raison et dénominateur |

Les tables `statistics` sont alimentées en ajout par `src/statistical_analysis.py`, hors dbt. Les résultats statistiques validés sont conservés dans DuckDB lors des reconstructions dbt. Les règles d'interprétation, notamment pour les données expérimentales pondérées, sont décrites dans `DECISIONS.md` et la spécification du dashboard.

Le rattachement principal des vues aux tables est le suivant : la Vue d'ensemble utilise les agrégats de performance et de type; la comparaison des modèles utilise `mart_model_performance` et `mart_answer_position_performance`; la comparaison des prompts utilise les marts principaux et expérimentaux dédiés; l'analyse statistique lit les quatre tables `statistics`; la performance technique lit les marts de latence et les intermédiaires; l'exploration lit les résultats détaillés intermédiaires. Le détail des filtres et graphiques attendus reste dans `SPECIFICATIONS/DASHBOARD.md`.

Le tableau de bord local lit uniquement `data/gold/benchmark.duckdb`. La reconstruction requiert les deux CSV Bronze, le code du dépôt et l'archive de transfert stockée hors du dépôt sous `/home/doria/backups/trivial-pursuit-benchmark/data/local_distribution/`; elle ne lance aucun benchmark ni appel API. Le README décrit la vérification de l'archive, la construction OBT, dbt, les analyses statistiques de référence et le lancement des modes du dashboard.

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
| Bronze | CSV questions et évaluations | En place; `answers.csv` est une reconstruction historique |
| Silver | OBT Parquet ZSTD | En place; 12 598 évaluations |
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
