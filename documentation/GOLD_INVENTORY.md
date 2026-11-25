# Inventaire Gold pour préparer Streamlit

État vérifié le **26 novembre 2026**. Cet inventaire décrit la base DuckDB réelle; il ne constitue pas une application Streamlit.

## Bilan de validation

- Silver contient les réponses finales des deux benchmarks principaux et des quatre stratégies expérimentales : **12 598 évaluations** au total, soit **10 598 réponses principales** et **2 000 réponses expérimentales**.
- Les deux benchmarks principaux ont chacun **5 299 identifiants uniques**; leurs ensembles sont identiques. Chaque stratégie couvre **500 identifiants uniques**; les quatre ensembles et l'ordre des choix sont identiques question par question.
- Il n'y a aucun doublon de clé logique et aucune erreur technique dans Silver ou Gold. L'échantillon expérimental recouvre nécessairement 500 questions du jeu principal : 12 598 est un nombre d'évaluations, pas un nombre de questions distinctes.
- Le manifeste Gold référence **7 fichiers Parquet** : questions, deux benchmarks principaux et quatre fichiers expérimentaux. Les fichiers Silver et leurs copies Gold ont la même taille et la même empreinte SHA-256.
- Le dernier `dbt build` a réussi le **26 novembre 2026** : **17 modèles**, **79 tests**, aucun échec. Il conserve les 11 modèles et 45 tests historiques, les 4 modèles et 23 tests expérimentaux, et ajoute 2 modèles et 11 tests de position.
- Le schéma Python `statistics` n'est pas géré par les modèles dbt. Il contient **7 runs**, **613 mesures**, **45 tests statistiques** et **33 lignes de dénombrement des exclusions**. Le run `prompt-study-json-diagnostic-v2-20261125` est présent et non provisoire.
- Les tables statistiques ont été contrôlées avant et après reconstruction : les 7 runs et leurs 613 mesures/45 tests n'ont pas changé. Le nouveau modèle ne crée pas de résultat statistique historique et le run JSON diagnostic est conservé.

Le build dbt a été vérifié sur la photographie actuelle. Il n'a pas été relancé lors de cette validation : les 7 sources sont inchangées depuis le build réussi, et une reconstruction identique n'apporterait pas de validation supplémentaire.

Pour un clone neuf, le paquet local des sept Parquet doit être transmis à part : l'autorisation de redistribution publique des cinq fichiers de réponses générées par le serveur du professeur n'a pas été établie. Le Parquet Gemma 3 local est suivi par Git avec l'attribution OpenTDB. Voir `README.md` pour les étapes de contrôle SHA-256, extraction et reconstruction. Les cinq réponses distantes et le paquet complet ne sont pas suivis par Git.

## Tables et champs disponibles

Les tables de benchmark principal ont une ligne par question, modèle et prompt dans l'intermediate. Les lignes de l'expérience restent dans leur propre famille de schémas.

### Questions et réponses principales

| Table | Lignes | Champs utiles |
| --- | ---: | --- |
| `staging.stg_questions` | 5 299 | `question_id`, `category`, `difficulty`, `question_type`, `question`, `correct_answer`, `incorrect_answers` |
| `staging.stg_ai_responses` | 10 598 | `question_id`, `model_name`, `prompt_id`, `prompt_text`, `ai_answer`, `ai_correct`, `format_valid`, `response_time_seconds`, `technical_error`, `evaluated_at`, `provider`, `runtime`, `execution_concurrency`, `finish_reason`, `completion_tokens`, `reasoning_tokens` |
| `intermediate.int_benchmark_results` | 10 598 | Colonnes de staging plus `evaluation_status`, `dataset_questions`, `is_completed`, `is_correct`, `is_incorrect_answer`, `is_format_invalid`, `is_technical_error` |
| `intermediate.int_answer_position` | 12 598 | Périmètre, expérience, `question_id`, modèle/prompt, réponse brute, lettre sélectionnée strictement valide, `correct_letter`, `correct_position`, `choice_count`, `position_reconstructed` |

### Réponses expérimentales

| Table | Lignes | Champs utiles |
| --- | ---: | --- |
| `experimental_staging.stg_experiment_responses` | 2 000 | `experiment_id`, `question_id`, `model_name`, `prompt_id`, `prompt_version`, `sample_stratum_id`, `sampling_weight`, `choice_order`, `choice_order_sha256`, `prompt_text`, `raw_response`, `interpreted_answer`, `ai_correct`, `format_valid`, `letter_valid`, latences, tokens, `finish_reason`, `technical_error`, `thinking_status`, `eligible_for_confirmatory_analysis` |
| `experimental_intermediate.int_experiment_results` | 2 000 | Colonnes de staging plus `category`, `difficulty`, `question_type`, `question`, `correct_answer`, `incorrect_answers`, `evaluation_status` |

### Marts principaux

| Table | Lignes | Indicateurs et dimensions |
| --- | ---: | --- |
| `marts.mart_global_performance` | 2 | Par modèle/prompt : `evaluated_questions`, `correct_answers`, `accuracy`, `format_compliance_rate`, `dataset_coverage_rate`, `technical_errors`; runtime et concurrence |
| `marts.mart_model_performance` | 2 | Indicateurs globaux plus `common_questions`, `common_correct_answers`, `common_accuracy` |
| `marts.mart_prompt_performance` | 2 | Indicateurs globaux par prompt et modèle |
| `marts.mart_category_performance` | 48 | Indicateurs globaux par catégorie |
| `marts.mart_difficulty_performance` | 6 | Indicateurs globaux par difficulté |
| `marts.mart_question_type` | 4 | Indicateurs globaux par type (`multiple`, `boolean`) |
| `marts.mart_response_time` | 2 | `timed_responses`, moyenne, médiane et P95; runtime et concurrence |
| `marts.mart_answer_quality` | 5 | `evaluation_status`, `responses`, `response_share` par modèle |
| `marts.mart_answer_position_performance` | 1 964 | Par périmètre/modèle ou stratégie/catégorie/difficulté/type/position : comptes stricts, formats invalides, lettres A–D, baseline et delta brut/pondéré |

Les marts `mart_category_performance`, `mart_difficulty_performance` et `mart_question_type` exposent aussi `random_baseline_accuracy` et `accuracy_minus_random_baseline`, recalculés pour chaque dimension.

### Marts expérimentaux

| Table | Lignes | Indicateurs |
| --- | ---: | --- |
| `experimental_marts.mart_experiment_prompt_performance` | 4 | `saved_responses`, `completed_responses`, `confirmatory_responses`, `technical_errors`, `format_valid_responses`, `correct_responses`, `weighted_accuracy`, `theoretical_random_accuracy`, `raw_sample_accuracy` |
| `experimental_marts.mart_experiment_response_time` | 4 | `timed_responses`, moyenne, P50, P95 et P99 par expérience, modèle et prompt |

### Analyses statistiques

| Table | Lignes actuelles | Champs utiles |
| --- | ---: | --- |
| `statistics.analysis_runs` | 7 | `analysis_id`, `scope`, `experiment_id`, `created_at`, `provisional`, `scope_metadata_json` |
| `statistics.descriptive_metrics` | 613 | `analysis_id`, `scope`, `group_key`, `metric_name`, `value`, `numerator`, `denominator`, `unit`, `method`, `ci_low`, `ci_high`, `metadata_json` |
| `statistics.inferential_tests` | 45 | `analysis_id`, `test_name`, `group_key`, `n_pairs`, p-values brute et Holm, taille d'effet et intervalle, `details_json` |
| `statistics.exclusion_counts` | 33 | `analysis_id`, `scope`, `reason`, `excluded_count`, `denominator` |

Pour le JSON, les indicateurs `accuracy_raw` et `accuracy_weighted` restent stricts. Le run diagnostique contient des noms distincts : `json_diagnostic_accuracy_all_500`, `json_diagnostic_accuracy_weighted`, `json_diagnostic_accuracy_interpretable`, les dénombrements par cause et des tests appariés dont le nom contient `json_diagnostic`. Ils ne doivent pas être combinés au score strict.

## Correspondance avec les pages prévues

| Page Streamlit | Sources Gold | Contenu possible |
| --- | --- | --- |
| Vue d'ensemble | `marts.mart_global_performance`, `marts.mart_question_type` | Questions évaluées, bonnes réponses, accuracy, format, couverture, erreurs, répartition par type |
| Comparaison des modèles | `marts.mart_model_performance`, `marts.mart_answer_position_performance` | Accuracy par modèle et effectif commun; biais de position, fréquence A–D, QCM/vrai-faux, baseline et erreurs de format |
| Comparaison des prompts | `marts.mart_prompt_performance`, `experimental_marts.mart_experiment_prompt_performance` | Benchmarks principaux et stratégies expérimentales dans des vues séparées; accuracy brute, pondérée et baseline aléatoire |
| Analyse statistique | `statistics.analysis_runs`, `statistics.descriptive_metrics`, `statistics.inferential_tests`, `statistics.exclusion_counts` | IC, tests appariés, p-values Holm, effets, exclusions; filtres par run et périmètre |
| Performance technique | `marts.mart_response_time`, `experimental_marts.mart_experiment_response_time`, intermédiaires | Latences, boxplots des durées brutes, outliers conservés, tokens disponibles, fin de génération, runtime, concurrence et état thinking |
| Exploration des questions et diagnostic | `intermediate.int_benchmark_results`, `experimental_intermediate.int_experiment_results` | Question, réponse brute, exactitude stricte, format, statut et métadonnées techniques |

## Limites à garder dans le dashboard

- Ne jamais additionner les lignes expérimentales aux résultats complets pour produire une accuracy combinée. Les 500 questions expérimentales sont un sous-échantillon du jeu principal.
- Toute proportion doit montrer son numérateur et son dénominateur. L'accuracy pondérée et l'accuracy brute sont deux indicateurs distincts.
- L'accuracy JSON stricte reste la mesure officielle. Le diagnostic de réponses récupérables est secondaire et agrégé; aucune colonne par réponse `diagnostic_correct` n'est stockée dans Gold.
- Pour explorer les causes par réponse, `raw_response`, `finish_reason`, `completion_tokens` et les validations sont disponibles dans l'intermediate expérimental. Les agrégats diagnostiques sont dans `statistics`; leur recalcul à la volée par Streamlit n'est pas nécessaire.
- Les p-values de McNemar et Cochran Q sont non pondérées et exploratoires pour le tirage disproportionné; afficher séparément les différences et IC pondérés.
- `statistics` est alimenté par Python, en ajout append-only, et non par dbt. Toute reconstruction dbt doit garder cette séparation et les runs existants.
