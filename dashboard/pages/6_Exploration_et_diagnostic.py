import pandas as pd
import streamlit as st

from dashboard.lib.common import database_guard, download_csv, page_header, pct
from dashboard.lib.data import query
from dashboard.lib.statistics import JSON_RUN, metric_value, metrics_for_run

page_header("Exploration et diagnostic", "Recherche dans les lignes Gold; les réponses brutes et scores historiques restent inchangés.")
if not database_guard(("intermediate.int_benchmark_results", "experimental_intermediate.int_experiment_results", "statistics.descriptive_metrics")):
    st.stop()

scope = st.radio("Jeu de réponses", ["Benchmarks complets", "Expériences de prompting"], horizontal=True)
table = "intermediate.int_benchmark_results" if scope == "Benchmarks complets" else "experimental_intermediate.int_experiment_results"
exp_clause = " where experiment_id='prompt-study-500-v1'" if scope == "Expériences de prompting" else ""
fields = ["model_name", "prompt_id", "category", "difficulty", "question_type"]
options = {}
for field in fields:
    values = query(f"select distinct {field} as value from {table}{exp_clause} order by value")
    options[field] = values.value.dropna().astype(str).tolist() if not values.empty else []

with st.expander("Filtres", expanded=True):
    cols = st.columns(3)
    selected = {}
    for i, field in enumerate(fields):
        label = {"model_name": "Modèle", "prompt_id": "Stratégie / prompt", "category": "Catégorie", "difficulty": "Difficulté", "question_type": "Type de question"}[field]
        with cols[i % 3]:
            selected[field] = st.multiselect(label, options[field], default=options[field], key=f"explore_{scope}_{field}")
    correctness = st.selectbox("Exactitude", ["Toutes", "Correctes", "Incorrectes", "Indisponible"], key=f"correct_{scope}")
    format_choice = st.selectbox("Respect du format", ["Tous", "Valide", "Invalide", "Indisponible"], key=f"format_{scope}")
    error_choice = st.selectbox("Erreur technique", ["Toutes", "Avec erreur", "Sans erreur"], key=f"error_{scope}")
    search = st.text_input("Rechercher dans le texte de la question ou de la réponse", key=f"search_{scope}")

clauses = []
params = []
for field in fields:
    vals = selected[field]
    if vals and len(vals) < len(options[field]):
        clauses.append(f"{field} in ({','.join('?' for _ in vals)})")
        params.extend(vals)
correct_column = "is_correct" if scope == "Benchmarks complets" else "ai_correct"
format_column = "is_format_invalid" if scope == "Benchmarks complets" else "format_valid"
if correctness == "Correctes":
    clauses.append(f"{correct_column} = true")
elif correctness == "Incorrectes":
    clauses.append(f"{correct_column} = false")
elif correctness == "Indisponible":
    clauses.append(f"{correct_column} is null")
if format_choice == "Valide":
    clauses.append(f"{format_column} " + ("= false" if scope == "Benchmarks complets" else "= true"))
elif format_choice == "Invalide":
    clauses.append(f"{format_column} " + ("= true" if scope == "Benchmarks complets" else "= false"))
elif format_choice == "Indisponible":
    clauses.append(f"{format_column} is null")
if error_choice == "Avec erreur":
    clauses.append("is_technical_error = true" if scope == "Benchmarks complets" else "technical_error is not null")
elif error_choice == "Sans erreur":
    clauses.append("is_technical_error = false" if scope == "Benchmarks complets" else "technical_error is null")
if search.strip():
    response_search = "ai_answer" if scope == "Benchmarks complets" else "coalesce(raw_response, interpreted_answer)"
    clauses.append(f"(question ilike ? or {response_search} ilike ?)")
    params.extend([f"%{search.strip()}%", f"%{search.strip()}%"])
where = (" where " + " and ".join(clauses)) if clauses else ""
if scope == "Expériences de prompting":
    where = (" where experiment_id='prompt-study-500-v1'" + (" and " + " and ".join(clauses) if clauses else ""))

if scope == "Benchmarks complets":
    sql = f"""select question_id, category, difficulty, question_type, question,
                     correct_answer, model_name, prompt_id, ai_answer,
                     ai_correct, format_valid, response_time_seconds, technical_error,
                     finish_reason, completion_tokens, reasoning_tokens, evaluated_at
              from {table}{where} order by question_id, model_name limit 1000"""
else:
    sql = f"""select experiment_id, question_id, category, difficulty, question_type,
                     question, correct_answer, model_name, prompt_id, raw_response,
                     interpreted_answer, ai_correct, format_valid, letter_valid,
                     response_time_seconds, prompt_tokens, completion_tokens, total_tokens,
                     finish_reason, technical_error, thinking_status, evaluated_at
              from {table}{where} order by question_id, prompt_id limit 1000"""

try:
    result = query(sql, params)
except Exception as exc:
    st.error(f"La requête de détail a échoué : {exc}")
    result = pd.DataFrame()
if result.empty:
    st.info("Aucune réponse ne correspond à ces filtres.")
else:
    st.caption(f"{len(result)} ligne(s) affichée(s), limite de 1 000. Affinez les filtres pour explorer un sous-ensemble.")
    st.dataframe(result, hide_index=True, width="stretch", height=520)
    download_csv("Exporter ce sous-ensemble filtré (CSV)", result, "reponses_filtrees_gold.csv", f"detail_export_{scope}")

if scope == "Expériences de prompting":
    st.divider()
    st.subheader("Diagnostic JSON · résultat secondaire")
    st.warning("Le score strict reste la mesure officielle. Aucun score diagnostique n'est attribué individuellement aux réponses dans Gold.")
    metrics = metrics_for_run(JSON_RUN)
    strict = metric_value(metrics, "accuracy_raw", "structured_json_v1")
    diag = metric_value(metrics, "json_diagnostic_accuracy_all_500", "structured_json_v1")
    weighted = metric_value(metrics, "json_diagnostic_accuracy_weighted", "structured_json_v1")
    interpretable = metric_value(metrics, "json_diagnostic_accuracy_interpretable", "structured_json_v1")
    format_rate = metric_value(metrics, "format_compliance", "structured_json_v1")
    recovered = metric_value(metrics, "json_diagnostic_recovered_invalid_responses", "structured_json_v1")
    recovered_correct = metric_value(metrics, "json_diagnostic_recovered_correct_responses", "structured_json_v1")
    uninterpretable = metric_value(metrics, "json_diagnostic_uninterpretable_invalid_responses", "structured_json_v1")
    names = [
        ("Accuracy stricte", f"{int(strict.numerator)}/{int(strict.denominator)} · {pct(strict.value)}" if strict is not None else "N/D", "Score historique Gold"),
        ("Accuracy diagnostique", f"{int(diag.numerator)}/{int(diag.denominator)} · {pct(diag.value)}" if diag is not None else "N/D", "Récupération secondaire sur le dénominateur expérimental complet"),
        ("Format strict valide", f"{int(format_rate.numerator)}/{int(format_rate.denominator)} · {pct(format_rate.value)}" if format_rate is not None else "N/D", "JSON conforme au protocole initial"),
        ("Réponses récupérables", f"{int(recovered.numerator)}/{int(recovered.denominator)}" if recovered is not None else "N/D", "Interprétation déterministe secondaire"),
        ("Bonnes réponses récupérées", f"{int(recovered_correct.numerator)}/{int(recovered_correct.denominator)}" if recovered_correct is not None else "N/D", "Score strict inchangé"),
        ("Ininterprétables", f"{int(uninterpretable.numerator)}/{int(uninterpretable.denominator)}" if uninterpretable is not None else "N/D", "Restent incorrectes dans l'accuracy diagnostique complète"),
    ]
    cols = st.columns(3)
    for col, (label, value, help_text) in zip(cols * 2, names):
        with col:
            st.metric(label, value, help=help_text)
    if interpretable is not None:
        st.info(f"Accuracy conditionnelle : {int(interpretable.numerator)}/{int(interpretable.denominator)} = {pct(interpretable.value)} parmi les 420 réponses interprétables. Cette mesure peut être biaisée par la sélection des réponses récupérables.")
    diagnostic_metrics = metrics.loc[metrics.metric_name.str.startswith("json_diagnostic_cause_") | metrics.metric_name.isin(["json_finish_reason_length", "json_completion_at_generation_limit", "json_raw_parse_failures", "json_reasoning_metadata_zero_responses"])]
    if not diagnostic_metrics.empty:
        diagnostic_metrics = diagnostic_metrics.loc[diagnostic_metrics.group_key.str.contains("structured_json_v1", regex=False), ["metric_name", "value", "numerator", "denominator", "method"]]
        st.dataframe(diagnostic_metrics, hide_index=True, width="stretch")
        download_csv("Exporter les métriques diagnostiques (CSV)", diagnostic_metrics, "diagnostic_json_gold.csv", "json_diagnostic_export")
    thinking = query("""select count(*) as total_rows,
                              count(*) filter (where reasoning_tokens is null) as missing,
                              count(*) filter (where reasoning_tokens > 0) as nonzero,
                              sum(reasoning_tokens) as token_sum
                       from experimental_intermediate.int_experiment_results
                       where experiment_id='prompt-study-500-v1'""").iloc[0]
    main_reasoning = query("""select count(*) filter (where reasoning_tokens > 0) as nonzero,
                                    sum(reasoning_tokens) as token_sum
                             from intermediate.int_benchmark_results""").iloc[0]
    st.caption(f"Les valeurs récupérées décrivent le lot, pas les réponses individuelles du tableau. Dans le benchmark complet, {int(main_reasoning.nonzero)} réponse(s) rapportent des tokens de raisonnement (total {int(main_reasoning.token_sum or 0)}). Les {int(thinking.total_rows)} lignes expérimentales rapportent {int(thinking.token_sum or 0)} token de raisonnement; métadonnées absentes : {int(thinking.missing)}.")
