# Spécifications du dashboard

## Statut

Application Streamlit multipage et identité visuelle validées fonctionnellement le **26 novembre 2026**. Les six pages, dont la comparaison par position et les boîtes de latence, ont passé les contrôles fonctionnels Streamlit. La Vue d'ensemble analytique est la page par défaut; les cinq autres vues restent accessibles dans la navigation. Elle lit Gold en lecture seule; aucune donnée ou table Gold n'est écrite par l'application. Une inspection visuelle dans un navigateur reste manuelle.

Lancement depuis la racine du dépôt après activation de `.venv` : `streamlit run dashboard/app.py` pour les six pages détaillées, ou `streamlit run dashboard/single_page.py` pour la synthèse monopage. Les deux entrées lisent le même Gold en lecture seule.

Structure en place : `dashboard/app.py` (navigation explicite et résolution portable de la racine), `dashboard/pages/` (six vues), `dashboard/lib/data.py` (requêtes DuckDB en lecture seule et cache), `dashboard/lib/statistics.py` (runs de référence) et `dashboard/lib/common.py` (thème et composants partagés). `.streamlit/config.toml` et le CSS définissent un fond bleu nuit et des accents bleu, violet, turquoise et ambre. Les graphiques sont rendus avec Plotly. Les pages exportent leurs tableaux filtrés en CSV lorsque cela est utile. L'exploration est limitée à 1 000 lignes par requête; les autres pages utilisent les agrégats SQL des marts.

L'accueil regroupe les KPI Gold, la comparaison aux baselines, un radar des dimensions de performance, la heatmap des catégories, la performance par difficulté, les répartitions correct/incorrect, les stratégies de prompt, les distributions de latence, les tests et tailles d'effet de référence, le diagnostic JSON et une synthèse calculée à partir des résultats Gold. Les filtres de cette page portent sur les modèles, catégories, difficultés et stratégies; les dénominateurs et périmètres restent affichés séparément.

La même Vue d'ensemble peut être exécutée seule via `dashboard/single_page.py`; elle réutilise la page multipage existante et inclut les graphiques de position. Elle ne supprime ni ne remplace les six pages détaillées. Un clone sans fichiers de réponses Silver ni Gold construit affiche un message de base manquante; les données de modèle nécessitent le paquet local décrit dans le README.

## Objectif

Permettre à l'équipe de comprendre les résultats des benchmarks, de filtrer les questions et de comparer les modèles sur des périmètres lisibles. Le dashboard ne lance pas de benchmark et ne modifie aucune donnée Bronze ou Silver.

## Sources et architecture cible

- Source analytique : tables Gold dans `data/gold/benchmark.duckdb`, construites par dbt avec le lignage `staging → intermediate → marts`.
- Champs nécessaires : `question_id`, catégorie, difficulté, type, modèle, prompt, réponse, exactitude, validité du format, temps de réponse, erreur et date d'évaluation.
- Pour expliquer une question, la table analytique devra pouvoir retrouver son texte et ses choix dans Silver, sans exposer la bonne réponse dans le prompt historique envoyé au modèle.
- Le dashboard doit lire les tables Gold et ne doit pas utiliser directement les Parquet Silver comme source normale.
- Les requêtes doivent être en lecture seule. Les agrégations sont à effectuer dans DuckDB/dbt lorsque Gold sera disponible, pour limiter les copies en mémoire dans WSL (limite connue : 3,7 Gio).
- L'inventaire vérifié des tables, colonnes, périmètres, volumes et rattachements aux pages est maintenu dans [`../GOLD_INVENTORY.md`](../GOLD_INVENTORY.md). Il décrit la couche réellement validée au 26 novembre 2026; le présent document réunit la spécification fonctionnelle et l'état des fonctionnalités implémentées.

## Indicateurs globaux

Afficher en haut de page des cartes avec :

- nombre de questions uniques évaluées;
- nombre de réponses correctes et accuracy;
- taux de réponses au format attendu;
- temps moyen de réponse et, si disponible, médiane et 95e percentile;
- nombre d'erreurs techniques et de réponses au format invalide.

Chaque indicateur doit afficher son dénominateur ou permettre de le voir immédiatement. Ne pas afficher un pourcentage sans le nombre de réponses qui le compose.

## Analyses à fournir

Présenter les performances filtrées :

- par catégorie OpenTDB;
- par difficulté (`easy`, `medium`, `hard`);
- par type de question (`multiple`, `boolean`);
- par modèle et identifiant de prompt.
- par position de la bonne réponse, avec les comptes bruts, la fréquence des lettres et la validité du format, en distinguant les benchmarks principaux des stratégies expérimentales.

Prévoir une vue de comparaison des modèles sur les mêmes questions lorsque les ensembles se recouvrent. Afficher l'effectif commun utilisé pour la comparaison afin qu'un modèle ne soit pas favorisé parce qu'il a répondu à un sous-ensemble différent.

Pour plusieurs stratégies expérimentales, afficher séparément accuracy brute et pondérée, l'intervalle à 95 %, la baseline aléatoire, les tests appariés, leurs p-values corrigées par Holm et les tailles d'effet. Identifier McNemar et Cochran Q standard comme non pondérés et exploratoires avec le plan disproportionné; ne pas les présenter comme preuve populationnelle.

## Filtres interactifs

- modèle (sélection multiple);
- périmètre (benchmark complet ou expérience, avec `experiment_id`);
- catégorie;
- difficulté;
- type de question;
- prompt;
- éventuellement validité de format et statut d'erreur pour diagnostiquer les sorties.

Tous les graphiques et indicateurs de la page doivent suivre les filtres choisis. Un bouton « Réinitialiser les filtres » doit rétablir la vue complète. Les filtres ne lancent aucun appel LLM.

## Graphiques et tableaux

- barres horizontales : accuracy par catégorie, avec l'effectif de chaque barre;
- comparaison par difficulté et par type;
- comparaison des modèles : accuracy, validité du format, latence et nombre de réponses;
- distribution des temps de réponse pour distinguer une moyenne représentative d'un petit nombre de valeurs longues;
- boîtes comparatives calculées sur toutes les durées mesurées; les valeurs extrêmes restent visibles et une échelle logarithmique facultative n'est disponible que pour des durées positives;
- répartition des positions correctes et exactitude stricte selon la position, en séparant QCM et vrai/faux et en reconstruisant l'ordre depuis le prompt enregistré;
- tableau de détail filtrable des questions et réponses, avec question, modèle, réponse, exactitude, format et durée.

Les graphiques doivent afficher les effectifs. Les catégories avec peu de questions ne doivent pas être interprétées sans leur volume.

## Définitions des métriques

- **Questions évaluées** : nombre distinct de `question_id` dans le périmètre filtré, par modèle et prompt.
- **Périmètre expérimental** : ne jamais additionner ses lignes aux résultats complets. Distinguer `experiment_id`, effectif brut, poids d'échantillonnage et couverture des réponses admissibles.
- **Accuracy** : réponses exactes divisées par les réponses terminées sans erreur technique. Une réponse générée mais hors format reste une réponse incorrecte pour cette métrique. Le dénominateur doit être visible dans les champs des marts.
- **Diagnostic JSON** : une récupération secondaire des réponses `structured_json_v1` mal formées ne remplace jamais l'accuracy stricte. Si cette analyse est affichée, l'étiqueter comme diagnostic et montrer son effectif interprétable à part.
- **Respect du format** : réponses respectant le format divisé par les réponses terminées sans erreur technique.
- **Baseline aléatoire** : moyenne de `1/k` sur les réponses terminées du groupe filtré, avec deux choix pour le vrai/faux et quatre pour les QCM; le delta est présenté en points de pourcentage. Il s'agit d'un repère descriptif.
- **Analyse de position** : la position correcte vient des options du prompt réellement sauvegardé. Une sortie hors format reste une erreur stricte et n'a pas de lettre interprétée; elle est dénombrée séparément. Les scores pondérés expérimentaux restent distincts des comptes bruts.
- **Latence** : valeur `response_time` mesurée par le script client. Présenter P50/P95/P99, nombre de durées, runtime et niveau de concurrence; une latence distante inclut le réseau et le proxy, une latence locale dépend de la machine et du serveur Ollama.
- Les erreurs techniques sont exclues des dénominateurs d'accuracy et de format, mais leur nombre doit rester visible.

Si les règles de calcul changent, les modifier de manière cohérente dans les modèles dbt, le dashboard et la documentation des décisions.

## Exigences techniques et d'usage

- Application Python avec Streamlit; Plotly produit les graphiques interactifs. Les deux dépendances sont déclarées dans `requirements.txt`.
- Connexion en lecture seule à DuckDB et requêtes limitées au périmètre filtré.
- Cache mémoire des lectures (90 secondes, 64 entrées au maximum), invalidé par la date de modification du fichier DuckDB; afficher la date de mise à jour des résultats.
- Une vue vide ou une table Gold absente doit produire un message clair, pas une erreur incompréhensible.
- Afficher le runtime (Ollama local ou LM Studio distant), les modèles, le prompt et le périmètre de données.
- Garder une interface lisible sur écran d'ordinateur et limiter les graphiques simultanés pour ne pas surcharger la mémoire.
- Les six pages testées sont Vue d'ensemble, Comparaison des modèles, Prompt Engineering, Analyse statistique, Performance technique et Exploration et diagnostic; la vue par position est ajoutée à la comparaison des modèles.
- Les clés API et autres secrets ne sont jamais lus par le dashboard ni affichés dans l'interface.

## Hors périmètre

- Démarrer ou interrompre le benchmark depuis le dashboard.
- Envoyer des prompts ou des questions à un modèle.
- Modifier Bronze, Silver, les fichiers de résultats ou les paramètres des modèles.
- Assimiler les conditions d'inférence locales et distantes, ou comparer leurs latences comme si seul le modèle changeait.
