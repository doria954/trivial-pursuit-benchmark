# Décisions techniques, métier et fonctionnelles

Ce registre explique les choix qui influencent les données et leur interprétation. État au 26 novembre 2026.

### Distribuer Silver avec contrôle de licence

Les questions OpenTDB sont attribuées et identifiées sous CC BY-SA 4.0. Gemma 3 provient d'une inférence locale Ollama; Gemma 4 et les expériences proviennent du serveur d'inférence du professeur, dont les conditions de redistribution ne sont pas établies. L'OBT rassemble ces résultats, donc `answers.csv`, `answers.parquet` et l'archive de reconstruction restent ignorés par Git. Le paquet local `obt-reconstruction-v1.zip` est préparé pour le transfert de travail demandé au professeur, avec manifeste, sommes SHA-256 et notice. Il ne doit pas être publié sans vérification des droits. Conséquence : un clone public a besoin de ce transfert local pour reconstruire les résultats sans nouveau benchmark.

Le paquet actuel contient les deux CSV Bronze nécessaires à l'OBT, un manifeste, des sommes SHA-256 et une notice. Il exclut Parquet redondants, sauvegardes, jetons, photographies Gold et DuckDB. Ses empreintes sont contrôlées avant reconstruction. Les données OpenTDB ne peuvent être présentées comme l'intégralité du catalogue : la collecte a atteint l'épuisement du jeton, mais les compteurs globaux annoncés avant et après n'ont pas été archivés.

## Données et architecture

### Séparer Bronze, Silver et Gold

- Bronze conserve les questions OpenTDB en CSV et les réponses reconstruites en CSV.
- Silver conserve une table dénormalisée OBT en Parquet ZSTD, une ligne par évaluation.
- Gold contient les tables analytiques DuckDB produites par dbt.

La reconstruction de l'OBT depuis les deux CSV évite les jointures répétées dans dbt. En contrepartie, les dimensions de question sont répétées pour chaque réponse; les questions doivent être dédupliquées par `question_id` pour mesurer la population du corpus.

### Reconstruire les réponses Bronze depuis Silver

Le 26 novembre 2026, `data/bronze/answers.csv` a été produit depuis les six Parquet courants explicitement listés dans `src/build_bronze_answers.py` : Gemma 3, Gemma 4 principal et les quatre stratégies de `prompt-study-500-v1`. Les fichiers `.before-*`, les photographies Gold et le fichier d'échantillonnage ne sont pas des sources de réponses. Le périmètre est donc de 10 598 lignes principales et 2 000 lignes expérimentales.

Ce fichier est une reconstruction des enregistrements conservés; il ne reproduit pas l'enveloppe HTTP originale. Les réponses historiques `ai_answer` sont recopiées sans transformation dans `response_raw`. Les colonnes originales sont conservées, et les deux périmètres sont marqués par `evaluation_scope`. Les données absentes (par exemple les paramètres de génération historiques ou l'interprétation stockée pour les deux benchmarks principaux) restent vides. La source ne contient aucun champ explicite de fournisseur; `inference_provider` est une annotation de provenance déterminée depuis les chemins et la documentation du projet, et non une valeur retournée avec chaque réponse.

Dans les deux Parquet principaux, `generation_parameters`, `prompt_tokens`, `total_tokens`, `letter_valid` et `interpreted_answer` ne sont pas enregistrés. Les colonnes `completion_tokens`, `reasoning_tokens` et `finish_reason` sont présentes mais sans valeur pour Gemma 3; le Parquet Gemma 4 principal contient ses valeurs de tokens et son `finish_reason`. `prompt_text`, `evaluated_at`, le temps, l'exactitude, la conformité du format, `ai_answer` et les champs disponibles sont conservés. La sortie ne prétend pas récupérer les en-têtes ou le corps HTTP complet.

Le script valide les effectifs et l'unicité à la granularité périmètre, expérience, question, modèle, prompt et version, puis publie le CSV par remplacement atomique. Les colonnes complexes futures sont sérialisées en JSON compact; les champs JSON déjà enregistrés comme texte restent tels quels. Le CSV n'est pas ajouté aux exceptions Git autorisant le suivi des données, car les conditions de redistribution des réponses distantes ne sont pas établies.

### Construire une source analytique unique

`src/build_silver_obt.py` réutilise le nettoyage et les `question_id` stables de `src/clean_questions.py`, puis associe chaque ligne de `answers.csv` à sa question Bronze. Il vérifie 5 299 questions, 12 598 évaluations, l'unicité de la clé d'évaluation et la compression ZSTD avant de publier le Parquet par remplacement atomique. La source dbt lit directement cette OBT; les snapshots dans Gold sont supprimés après validation.

Les anciens Parquet de questions et réponses et les snapshots Gold sont conservés hors du dépôt dans `/home/doria/backups/trivial-pursuit-benchmark/data/archive/pre-obt-20261126/` avec leurs empreintes. Ils restent disponibles comme archive, mais ne sont plus des sources analytiques.

### Utiliser DuckDB et dbt

DuckDB fournit un fichier analytique persistant, adapté à l'environnement local et au Parquet. dbt rend les transformations lisibles, ordonnées et contrôlables par lignage : sources → staging → intermediate → marts. Les modèles sont matérialisés en tables. La configuration limite DuckDB à un thread et à 1 Gio de mémoire pour respecter la mémoire limitée de WSL.

Les dépendances analytiques sont limitées à DuckDB 1.4.x, dbt Core 1.11.x et dbt-duckdb 1.11.x, compatibles avec Python 3.13 dans l'environnement `.venv` du projet.

## Évaluation des modèles

### Garder un prompt reproductible

Le prompt `letter_choice_v1` demande une seule lettre, en anglais, sans explication. La bonne réponse n'est pas envoyée au modèle. Les options sont mélangées de façon déterministe par question et identifiant de prompt, ce qui garde le même ordre lors d'une reprise. La température est réglée à zéro.

### Séparer les résultats et les conditions d'exécution

Les résultats historiques d'Ollama et des modèles distants sont maintenant réunis dans l'OBT Silver, avec une ligne par question, modèle et prompt. Les Parquet séparés de reprise ont été archivés. Les runners existants peuvent toujours produire des fichiers de travail séparés; dbt ne les lit pas directement et l'OBT doit être reconstruite depuis Bronze pour intégrer une nouvelle évaluation.

Les lignes de staging conservent le fournisseur, le runtime, le prompt, la concurrence et les paramètres disponibles. Pour le benchmark distant fini, le runtime est LM Studio, la concurrence est 2 et le thinking est désactivé par `reasoning_effort=none` et `chat_template_kwargs.enable_thinking=false`.

### Sauvegarder progressivement et reprendre sans doublons

Le benchmark écrit ses résultats de travail par points de contrôle et peut reprendre les évaluations déjà réussies pour la même question, le même modèle et le même prompt; les erreurs techniques peuvent être retentées. L'OBT analytique conserve une ligne par évaluation complète. Les questions sans réponse ne sont pas des mauvaises réponses : elles ne sont pas ajoutées à l'intermediate et réduisent seulement le taux de couverture.

### Définir les indicateurs

- **Accuracy** : bonnes réponses divisées par les réponses terminées sans erreur technique. Une réponse hors format reste une réponse terminée incorrecte.
- **Respect du format** : réponses au bon format divisées par les réponses terminées sans erreur technique.
- **Couverture** : questions évaluées divisées par les 5 299 questions disponibles.
- **Taux d'erreurs techniques** : erreurs techniques divisées par les questions tentées.
- **Latence** : les marts présentent moyenne, médiane et 95e percentile des durées valides.

Les nombres et dénominateurs accompagnent les taux pour éviter de comparer des pourcentages issus de périmètres différents.

### Comparer sur les questions communes

Les comparaisons de modèles utilisent les identifiants de question partagés, et `mart_model_performance` expose `common_questions` et `common_accuracy`. Les benchmarks Gemma 3 et Gemma 4 sont terminés et le périmètre commun actuel couvre les 5 299 questions; il n'est plus provisoire.

### Interpréter les temps avec prudence

La latence locale dépend de la machine, de la mémoire WSL et du serveur Ollama. La latence distante comprend le réseau, le proxy, la file d'attente et LM Studio. La concurrence est aussi différente. Les écarts ne doivent donc pas être attribués au seul modèle.

## Décisions pour l'expérience de prompt

### Échantillon stratifié de 500 questions

Les strates sont les combinaisons catégorie × difficulté × type de question. Dans le Silver actuel, 5 299 questions forment 141 strates occupées. L'allocation commence par deux observations dans chaque strate de population d'au moins deux, et recense complètement toute strate de population un. Le solde est réparti au prorata des capacités restantes selon la méthode des plus forts restes. Cette règle garantit un effectif exploitable pour estimer la variance dans chaque strate non exhaustive, tout en gardant les petites strates dans l'expérience.

Pour chaque ligne, le poids est `population_count / sample_count`. La moyenne pondérée de l'échantillon est donc cohérente avec les 5 299 questions du dataset. Le manifeste conserve les effectifs, la graine, l'empreinte de la source et la liste d'identifiants via une empreinte dédiée. Une même graine et une même source redonnent le même échantillon.

Le fichier de sélection est immuable : une commande répétée vérifie le contenu et ne le remplace pas. Si le Silver ou la méthode d'allocation change, créer un nouvel `experiment_id`.

L'incertitude des proportions pondérées doit utiliser la variance stratifiée avec correction de population finie, calculée à partir de la variance observée dans chaque strate. Une strate de population un est recensée : sa contribution à la variance d'échantillonnage est nulle. L'allocation n'a pas de strate à un seul tirage lorsque sa population dépasse un. Si des erreurs ou des réponses manquantes réduisent ensuite une strate à un seul résultat, ne pas faire de bootstrap à l'intérieur de cette strate; signaler le manque d'information, regrouper des strates comparables défini avant analyse, ou utiliser une méthode adaptée au plan d'échantillonnage. La couverture et les non-réponses doivent rester visibles.

### Même ordre d'options et aucun changement historique

Les quatre prompts partagent exactement les 500 questions et le mélange de choix calculé avec la graine historique de `letter_choice_v1`. Cette graine dépend de `question_id` et de l'identifiant `letter_choice_v1`, et non du prompt expérimental. Le texte zero-shot reste identique à la version historique. Les options sont construites avant le prompt; la réponse attendue n'est pas passée à `build_prompt`.

Les exemples few-shot sont deux exemples synthétiques basés sur des codes inventés, sans question ni réponse tirée d'OpenTDB. Le prompt expert demande une vérification factuelle mais aucune explication. Le prompt JSON demande uniquement `{"answer":"A"}`. La validation distingue syntaxe/structure, appartenance de la lettre aux options, puis exactitude.

Les réponses historiques ne sont pas copiées automatiquement dans l'expérience. Leur ordre est reproductible, mais le Parquet historique n'enregistre pas les paramètres de génération complets ligne par ligne; il ne permet donc pas d'établir que toutes les conditions sont identiques. Une réponse historique ne pourra être réutilisée qu'après vérification explicite de toutes les conditions requises.

Toute modification du texte d'une stratégie doit augmenter son `prompt_version`; utiliser un nouvel `experiment_id` pour changer les paramètres d'exécution ou le plan de sélection. Cela empêche de mélanger des versions différentes dans un même fichier de reprise.

### Exécution distante strictement contrôlée

Le runner expérimental ne contacte que `Gemma-4-12b`, fixe la température à zéro, envoie `reasoning_effort=none` et `chat_template_kwargs.enable_thinking=false`, et plafonne la concurrence à deux. Un verrou commun à toutes les stratégies d'une expérience évite que deux processus portent la concurrence effective au-dessus de deux. Il réutilise la gestion 429 déjà présente. Ces options décrivent la requête envoyée; les métadonnées retournées sont contrôlées séparément. Un token de raisonnement non nul ou absent est enregistré et exclu de l'analyse confirmatoire, sans réécrire les réponses historiques.

Chaque expérience porte un identifiant propre. Les réponses sont sauvegardées sous `data/silver/experiments/<experiment_id>/results/Gemma-4-12b/`, une partition par stratégie et version. La clé logique comprend expérience, question, modèle, prompt et version. La sauvegarde atomique à chaque réponse donne la reprise après interruption; les réponses terminées ne sont pas renvoyées.

## Protocole statistique des expériences

- **Baseline aléatoire** : pour une question avec `k` choix, la probabilité théorique de réussite est `1/k`. Calculer la baseline avec les mêmes poids d'échantillonnage; les questions vrai/faux ont deux choix et ne doivent pas être assimilées aux questions à choix multiples. Si une significativité face au hasard est requise, utiliser le calcul binomial de probabilités variables (Poisson-binomial) ou une simulation reproductible question par question; une loi binomiale simple n'est pas adaptée lorsque `k` varie.
- **Accuracy brute et pondérée** : publier le nombre de réussites sur le nombre admissible, la proportion brute des 500 et l'estimation pondérée avec les poids `N_h/n_h`. Les réponses non conformes au format restent des échecs si elles sont générées; les erreurs techniques sont à part.
- **Intervalle à 95 %** : pour le résultat pondéré, utiliser une variance stratifiée avec correction de population finie et publier aussi les effectifs par strate. Ne pas employer un Wilson simple comme s'il s'agissait d'un échantillon aléatoire simple. Pour une différence appariée, calculer la différence par question, puis sa moyenne et sa variance par strate.
- **McNemar** : rapporter le test apparié non pondéré sur les paires discordantes comme analyse secondaire descriptive, sur l'intersection des questions admissibles aux deux stratégies. Il suppose des paires indépendantes et ne corrige pas un tirage disproportionné; sa p-value ne doit pas être présentée comme une inférence représentative de la population. Pour la conclusion pondérée, privilégier la différence appariée pondérée et sa variance fondée sur le plan stratifié.
- **Q de Cochran** : test global secondaire pour au moins trois stratégies, uniquement sur l'intersection des questions ayant un résultat binaire admissible dans chaque stratégie. Le Q standard est non pondéré : son interprétation populationnelle est limitée pour cet échantillon disproportionné. Les questions exclues, le nombre de cas complets et l'amplitude pondérée des accuracies (maximum moins minimum, en points) sont à publier.
- **Holm** : après un test omnibus pertinent, corriger les tests McNemar deux à deux par Holm. Définir la famille de comparaisons avant l'analyse; corriger également si plusieurs familles de modèles ou sous-groupes sont testées.
- **Tailles d'effet** : publier la différence d'accuracy appariée en points de pourcentage, son intervalle pondéré et le tableau des désaccords; pour McNemar, rapporter le rapport des désaccords avec ses limites si une cellule vaut zéro. Pour le Q, rapporter le nombre de questions complètes et une mesure globale, sans confondre significativité et importance pratique.
- **Latence** : calculer P50, P95 et P99 sur les durées mesurées, indiquer le nombre de durées et les erreurs exclues. Les latences sont descriptives; les conditions distantes et locales ne sont pas comparables comme si seul le modèle changeait.

Les 5 299 questions restent le périmètre des statistiques descriptives du benchmark complet. Les tests et intervalles de l'expérience répondent à une question d'inférence sur l'échantillon stratifié; ils ne doivent pas être mélangés aux marts du benchmark complet. L'implémentation Python utilise SciPy pour les intervalles t et Statsmodels pour les intervalles de proportion, McNemar exact, Cochran Q et la correction de Holm.

### Enregistrer les analyses dans Gold sans écraser l'historique

Le script `src/statistical_analysis.py` lit les tables dbt en lecture seule, puis stocke ses sorties dans le schéma DuckDB `statistics`. Quatre tables séparent les exécutions, les mesures descriptives, les tests et les exclusions. Chaque lancement exige un `analysis_id` neuf; une collision est refusée et aucune réponse de benchmark ni analyse précédente n'est remplacée. Une analyse incomplète est refusée par défaut. L'option `--allow-partial` permet uniquement d'enregistrer des descriptifs provisoires et omet les tests.

Pour le benchmark complet, la baseline aléatoire est la moyenne de `1/k` par question, où `k` est le nombre réel de choix (deux pour vrai/faux). L'accuracy Wilson est conservée comme intervalle indicatif sous un modèle de répétition; les 5 299 questions constituent le recensement observé et cet intervalle n'exprime pas une incertitude de sondage sur ce même jeu fini.

Pour comparer Gemma 3 et Gemma 4, les résultats sont appariés par identifiant de question. McNemar exact est non pondéré et exploratoire; le rapport des désaccords et son IC binomial exact décrivent la taille d'effet. Une réponse Gemma 4 dont `reasoning_tokens` est non nul est exclue de ce test, sans être retirée des métriques descriptives. L'IC t de la différence appariée complète est indicatif sous répétition.

Pour les prompts expérimentaux, l'accuracy pondérée et l'IC de différence s'appuient sur `N_h/n_h`, la variance observée dans chaque strate et la correction de population finie. Les strates recensées contribuent zéro à la variance. Une différence appariée peut être négative; son IC n'est donc pas tronqué aux bornes [0, 1]. La baseline aléatoire pondérée utilise les mêmes poids. Les p-values de McNemar exact sont non pondérées et corrigées par Holm au sein de la famille des six comparaisons par paires. Cochran Q est également non pondéré et sert de test global exploratoire. Les p-values ne sont pas des inférences représentatives du plan disproportionné; les tailles d'effet et IC pondérés restent présentés séparément.

Les résultats de l'analyse complète sont dans le run `final-complete-v2-20261125`; ceux de l'expérience sont dans `prompt-study-500-final-20261125`. Les runs de reprise antérieurs restent conservés dans Gold, mais ces identifiants désignent les analyses finales à consulter.

### Séparer score JSON strict et récupération diagnostique

Le prompt `structured_json_v1` et son score historique appliquent le protocole à la lettre : le texte brut doit être un objet JSON, avoir exactement la clé `answer` et contenir une seule lettre majuscule parmi les choix. Une clôture Markdown, une explication ou une sortie tronquée reste hors format et incorrecte dans les métriques officielles. Les réponses brutes, `format_valid`, `letter_valid` et `ai_correct` de Silver ne sont jamais réécrits.

Un diagnostic distinct peut récupérer un seul objet JSON valide dans une clôture Markdown, un unique objet entouré de texte, ou une lettre annoncée explicitement. Il vérifie ensuite cette lettre contre les choix, puis compare le texte de l'option à la réponse attendue. Les réponses ambiguës ou tronquées sans réponse explicite restent incorrectes dans le diagnostic. Cette règle explique les cas récupérés sans prétendre réévaluer la qualité du raisonnement. Le diagnostic expose séparément l'accuracy sur les 500 questions et l'accuracy conditionnelle aux réponses interprétables; cette dernière peut être biaisée par le fait que certaines réponses sont plus faciles à interpréter.

Les comparaisons appariées diagnostiques remplacent le résultat JSON strict seulement dans un jeu secondaire explicitement nommé; les tests stricts sont conservés en parallèle. Les différences d'accuracy restent pondérées par strates et leurs IC utilisent la correction de population finie. Les tests de McNemar et Q restent non pondérés et exploratoires. Les chiffres détaillés sont dans `documentation/CURRENT.md` et le run de référence `prompt-study-json-diagnostic-v2-20261125`.

## Dashboard Streamlit en lecture seule

L'application sépare le point d'entrée, les pages, les requêtes DuckDB, les sélecteurs de runs statistiques et les composants visuels. Elle se connecte à `data/gold/benchmark.duckdb` en lecture seule. Le cache mémoire est de courte durée et sa clé inclut la date de modification du fichier DuckDB, afin de ne pas servir des lectures obsolètes après une reconstruction.

Les résultats expérimentaux restent distincts des benchmarks complets. Les pages statistiques n'agrègent pas les runs append-only : elles proposent seulement les identifiants de référence complets, prompt et diagnostic JSON. Le diagnostic JSON est présenté comme secondaire, sans score par réponse. La page d'exploration borne le chargement à 1 000 lignes et permet de resserrer les filtres dans SQL, pour limiter l'usage mémoire WSL.

La configuration graphique et la commande de lancement sont documentées dans `documentation/SPECIFICATIONS/DASHBOARD.md` et le README. Streamlit et Plotly sont les seules dépendances nouvelles du tableau de bord; aucun secret n'est lu par l'application.

L'accueil est la page par défaut de la navigation Streamlit explicite et contient les vues synthétiques du projet. Les cinq autres pages restent dédiées aux comparaisons et à l'exploration détaillée. Les graphiques utilisent seulement les colonnes et métriques réelles de Gold; les conclusions sont dérivées des tables sélectionnées. Les couleurs sont stables par modèle et stratégie. Les exports CSV portent sur les tables filtrées affichées, et l'exploration limite chaque résultat à 1 000 lignes.

### Analyse de position et latences en boîte

Le 26 novembre 2026, les positions ont été ajoutées sans recalculer ni modifier les réponses historiques. La source privilégiée est le bloc `Options:` du prompt stocké, découpé après la dernière question de la requête afin d'ignorer les exemples internes d'un prompt few-shot. L'expérience possède en plus `choice_order`, vérifié pour chacune de ses 2 000 lignes. La validation retrouve 2 ou 4 options et une unique bonne réponse pour les 12 598 évaluations. Si ces contrôles échouent à l'avenir, dbt échoue au lieu d'inventer la position.

La lettre sélectionnée est conservée uniquement si les colonnes de validation stricte déjà produites indiquent un format et une lettre valides. Pour `ai_answer`, les espaces finaux enregistrés (notamment les retours de ligne de Gemma 3) sont retirés uniquement pour extraire la lettre; `raw_response` et `format_valid` ne sont pas changés. Une sortie invalide reste une erreur dans l'accuracy stricte et ne devient pas une sélection A–D.

Les positions sont descriptives : l'ordre a été généré de manière déterministe depuis l'identifiant de question et le prompt, et la comparaison par position ne neutralise pas les différences de contenu entre groupes. Le dashboard affiche les effectifs, sépare `multiple` et `boolean`, et conserve les formats invalides à part. La baseline aléatoire `1/k` et son écart sont disponibles dans les marts par catégorie, difficulté et type; ce n'est pas un test statistique contre le hasard.

Les boxplots de latence utilisent les mesures individuelles existantes, sans couper les extrêmes. L'échelle logarithmique est facultative; elle ne s'affiche correctement que pour des valeurs strictement positives. La latence demeure une mesure client dépendante du réseau, du runtime, de la concurrence et de la machine.
# Dossiers dbt limités aux trois étapes de transformation — 26 novembre 2026

Les fichiers des expériences sont rangés dans les mêmes dossiers `staging/`, `intermediate/` et `marts/` que les autres modèles, et le dossier `experimental/` est supprimé une fois vide. Cette organisation conserve un lignage dbt simple sans perdre les analyses ni leurs tests. Les noms explicites, les tags `benchmark_principal` / `experimentation`, la colonne de périmètre des analyses partagées et la variable `enable_experimental_models` gardent la distinction fonctionnelle. Les schémas Gold `experimental_*` sont conservés pour assurer la compatibilité avec les analyses statistiques et le dashboard existants.
