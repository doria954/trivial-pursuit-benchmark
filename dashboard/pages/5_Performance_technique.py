import plotly.express as px
import pandas as pd
import streamlit as st

from dashboard.lib.common import MODEL_COLORS, PROMPT_COLORS, PROMPT_LABELS, database_guard, download_csv, layout_chart, page_header, pct
from dashboard.lib.data import query
from dashboard.lib.statistics import COMPLETE_RUN, PROMPT_RUN, metric_value, metrics_for_run

page_header("Performance technique", "Latence, tokens, format et métadonnées de thinking selon les colonnes réellement enregistrées.")
if not database_guard(("intermediate.int_benchmark_results", "experimental_intermediate.int_experiment_results", "marts.mart_response_time", "experimental_marts.mart_experiment_response_time")):
    st.stop()

scope = st.radio("Périmètre", ["Benchmarks complets", "Expériences de prompting"], horizontal=True)
if scope == "Benchmarks complets":
    frame = query("""select model_name, prompt_id, timed_responses, mean_response_time_seconds,
                           median_response_time_seconds, p95_response_time_seconds
                    from marts.mart_response_time where prompt_id='letter_choice_v1' order by model_name""")
    run_metrics = metrics_for_run(COMPLETE_RUN)
    rows = []
    for _, row in frame.iterrows():
        group = f"model_name={row.model_name} | prompt_id={row.prompt_id}"
        def val(name):
            found = run_metrics.loc[run_metrics.group_key.eq(group) & run_metrics.metric_name.eq(name)]
            return found.iloc[0].value if not found.empty else None
        rows.append({
            "model_name": row.model_name, "prompt_id": row.prompt_id,
            "n": int(row.timed_responses), "mean": row.mean_response_time_seconds,
            "p50": row.median_response_time_seconds, "p95": row.p95_response_time_seconds,
            "p99": val("latency_p99_seconds"), "sd": val("latency_sd_seconds"),
            "completion_tokens": val("completion_tokens_mean"),
            "reasoning_tokens": val("reasoning_tokens_mean"),
            "reasoning_sum": val("reasoning_tokens_sum"),
        })
    summary = pd.DataFrame(rows)
    detail = query("""select model_name, prompt_id, floor(response_time_seconds*2)/2 as latence_s,
                           count(*) as reponses
                    from intermediate.int_benchmark_results
                    where prompt_id='letter_choice_v1' and response_time_seconds is not null
                    group by model_name, prompt_id, latence_s order by model_name, latence_s""")
    thinking_summary = query("""select count(*) filter (where reasoning_tokens is null) as missing,
                                      count(*) filter (where reasoning_tokens > 0) as nonzero,
                                      sum(reasoning_tokens) as token_sum,
                                      max(reasoning_tokens) as max_tokens
                               from intermediate.int_benchmark_results""").iloc[0]
    st.subheader("Benchmarks complets")
    if not summary.empty:
        view = summary.rename(columns={"model_name": "Modèle", "n": "Durées mesurées", "mean": "Moyenne (s)", "p50": "P50 (s)", "p95": "P95 (s)", "p99": "P99 (s)", "sd": "Écart-type (s)", "completion_tokens": "Tokens réponse moyens", "reasoning_tokens": "Tokens reasoning moyens", "reasoning_sum": "Tokens reasoning total"})
        st.dataframe(view.drop(columns=["prompt_id"]), hide_index=True, width="stretch")
        download_csv("Exporter le résumé technique (CSV)", view, "performance_technique_models.csv", "technical_complete_csv")
    st.caption("Les tokens sont affichés comme N/D lorsque la métadonnée n'a pas été fournie; cette absence n'est pas transformée en zéro.")
    if not detail.empty:
        chart = px.bar(detail, x="latence_s", y="reponses", color="model_name", barmode="overlay", opacity=.72, color_discrete_map=MODEL_COLORS, labels={"latence_s": "Latence (s), tranches de 0,5 s", "reponses": "Nombre de réponses", "model_name": "Modèle"}, title="Distribution des temps de réponse")
        st.plotly_chart(layout_chart(chart, 380), width="stretch")
    st.subheader("Dispersion et valeurs extrêmes")
    log_latency = st.checkbox("Échelle logarithmique", value=False, key="complete_latency_log")
    model_names = frame.model_name.dropna().unique().tolist() if not frame.empty else []
    if model_names:
        marks = ",".join("?" for _ in model_names)
        raw_latency = query(
            f"select model_name, response_time_seconds as latence_s from intermediate.int_benchmark_results where prompt_id='letter_choice_v1' and response_time_seconds is not null and model_name in ({marks})",
            tuple(model_names),
        )
    else:
        raw_latency = pd.DataFrame(columns=["model_name", "latence_s"])
    if log_latency and not raw_latency.empty and (raw_latency.latence_s <= 0).any():
        st.warning("L'échelle logarithmique ne peut représenter les durées nulles ou négatives; elles restent incluses dans les statistiques et le CSV.")
    box = px.box(raw_latency, x="model_name", y="latence_s", color="model_name", points="outliers", color_discrete_map=MODEL_COLORS,
                 labels={"model_name":"Modèle", "latence_s":"Latence client (s)"}, title="Distribution complète des latences mesurées")
    if log_latency:
        box.update_yaxes(type="log")
    st.plotly_chart(layout_chart(box, 400), width="stretch")
    download_csv("Exporter les latences brutes filtrées (CSV)", raw_latency, "latences_benchmarks.csv", "complete_latency_csv")
    st.caption("Les boîtes utilisent toutes les durées disponibles; les points isolés signalent les valeurs extrêmes, qui ne sont ni tronquées ni retirées. La mesure inclut les conditions de runtime propres à chaque modèle.")
    g4 = summary.loc[summary.model_name.eq("Gemma-4-12b")]
    if int(thinking_summary.nonzero or 0) > 0:
        st.warning(f"Exception historique : {int(thinking_summary.nonzero)} réponse(s) rapportent des tokens de raisonnement, pour un total de {int(thinking_summary.token_sum or 0)} (maximum par réponse : {int(thinking_summary.max_tokens or 0)}). Ces réponses restent dans les descriptifs et sont exclues des tests confirmatoires concernés.")
    st.info("Gemma 3 est local (Ollama) et Gemma 4 distant (proxy/runtime LM Studio). Réseau, machine, runtime et concurrence empêchent d'attribuer les écarts de latence au seul modèle.")
else:
    frame = query("""select prompt_id, timed_responses, mean_response_time_seconds,
                           p50_response_time_seconds, p95_response_time_seconds, p99_response_time_seconds
                    from experimental_marts.mart_experiment_response_time
                    where experiment_id='prompt-study-500-v1' order by prompt_id""")
    stats = metrics_for_run(PROMPT_RUN)
    rows = []
    for _, row in frame.iterrows():
        group = f"model_name=Gemma-4-12b | prompt_id={row.prompt_id} | experiment_id=prompt-study-500-v1"
        def val(name):
            found = stats.loc[stats.group_key.eq(group) & stats.metric_name.eq(name)]
            return found.iloc[0].value if not found.empty else None
        rows.append({"prompt_id": row.prompt_id, "Durées": int(row.timed_responses), "Moyenne (s)": row.mean_response_time_seconds, "P50 (s)": row.p50_response_time_seconds, "P95 (s)": row.p95_response_time_seconds, "P99 (s)": row.p99_response_time_seconds, "Écart-type (s)": val("latency_sd_seconds"), "Tokens prompt moyens": val("prompt_tokens_mean"), "Tokens réponse moyens": val("completion_tokens_mean"), "Tokens totaux moyens": val("total_tokens_mean"), "Tokens reasoning moyens": val("reasoning_tokens_mean")})
    summary = pd.DataFrame(rows)
    detail = query("""select prompt_id, floor(response_time_seconds*2)/2 as latence_s, count(*) as reponses
                    from experimental_intermediate.int_experiment_results
                    where experiment_id='prompt-study-500-v1' and response_time_seconds is not null
                    group by prompt_id, latence_s order by prompt_id, latence_s""")
    if summary.empty:
        st.info("Aucune mesure de latence expérimentale n'est disponible.")
    else:
        labels = PROMPT_LABELS
        summary["Stratégie"] = summary.prompt_id.map(labels)
        st.dataframe(summary.drop(columns=["prompt_id"]), hide_index=True, width="stretch")
        download_csv("Exporter le résumé technique (CSV)", summary, "performance_technique_prompts.csv", "technical_prompt_csv")
    if not detail.empty:
        detail["Stratégie"] = detail.prompt_id.map(PROMPT_LABELS)
        chart = px.bar(detail, x="latence_s", y="reponses", color="Stratégie", barmode="overlay", opacity=.72, color_discrete_map={PROMPT_LABELS[k]: v for k, v in PROMPT_COLORS.items()}, labels={"latence_s": "Latence (s), tranches de 0,5 s", "reponses": "Nombre de réponses"}, title="Distribution des temps de réponse par stratégie")
        st.plotly_chart(layout_chart(chart, 380), width="stretch")
    st.subheader("Dispersion et valeurs extrêmes")
    strategy_options = query("select distinct prompt_id from experimental_intermediate.int_experiment_results where experiment_id='prompt-study-500-v1' order by prompt_id")["prompt_id"].tolist()
    selected_strategies = st.multiselect("Stratégies de latence", strategy_options, default=strategy_options, key="latency_prompt_filter")
    log_latency = st.checkbox("Échelle logarithmique", value=False, key="prompt_latency_log")
    if selected_strategies:
        smarks = ",".join("?" for _ in selected_strategies)
        raw_latency = query(f"select prompt_id, response_time_seconds as latence_s from experimental_intermediate.int_experiment_results where experiment_id='prompt-study-500-v1' and response_time_seconds is not null and prompt_id in ({smarks})", tuple(selected_strategies))
    else:
        raw_latency = pd.DataFrame(columns=["prompt_id", "latence_s"])
    raw_latency["Stratégie"] = raw_latency.prompt_id.map(PROMPT_LABELS) if not raw_latency.empty else []
    if log_latency and not raw_latency.empty and (raw_latency.latence_s <= 0).any():
        st.warning("L'échelle logarithmique ne peut représenter les durées nulles ou négatives; elles restent incluses dans les statistiques et le CSV.")
    box = px.box(raw_latency, x="Stratégie", y="latence_s", color="Stratégie", points="outliers",
                 color_discrete_map={PROMPT_LABELS[k]: v for k, v in PROMPT_COLORS.items()},
                 labels={"latence_s":"Latence client (s)"}, title="Distribution complète des latences par stratégie")
    if log_latency:
        box.update_yaxes(type="log")
    st.plotly_chart(layout_chart(box, 400), width="stretch")
    download_csv("Exporter les latences brutes filtrées (CSV)", raw_latency, "latences_strategies.csv", "prompt_latency_csv")
    st.caption("Les quartiles utilisent toutes les durées disponibles. Les valeurs extrêmes sont montrées comme points et conservées dans le CSV.")
    thinking_summary = query("""select count(*) as total_rows,
                                      count(*) filter (where reasoning_tokens is null) as missing,
                                      count(*) filter (where reasoning_tokens > 0) as nonzero,
                                      sum(reasoning_tokens) as token_sum
                               from experimental_intermediate.int_experiment_results
                               where experiment_id='prompt-study-500-v1'""").iloc[0]
    if int(thinking_summary.nonzero or 0) == 0 and int(thinking_summary.missing or 0) == 0:
        st.success(f"Les {int(thinking_summary.total_rows)} évaluations expérimentales ont des métadonnées disponibles et rapportent zéro token de raisonnement.")
    else:
        st.warning(f"Métadonnées expérimentales : {int(thinking_summary.total_rows - thinking_summary.missing)} présentes, {int(thinking_summary.missing)} absentes; tokens de raisonnement non nuls dans {int(thinking_summary.nonzero)} lignes.")

st.caption("Le taux de respect du format figure dans les pages Vue d’ensemble et Prompt Engineering. Il est calculé dans Gold et n'est pas recalculé ici.")
