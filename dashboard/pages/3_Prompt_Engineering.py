import plotly.express as px
import pandas as pd
import streamlit as st

from dashboard.lib.common import PROMPT_COLORS, PROMPT_EXPLANATIONS, PROMPT_LABELS, database_guard, download_csv, layout_chart, page_header, pct
from dashboard.lib.data import query
from dashboard.lib.statistics import JSON_RUN, PROMPT_RUN, metric_value, metrics_for_run

page_header("Prompt engineering", "Comparaison des stratégies sur l'échantillon commun; résultats bruts et pondérés séparés.")
if not database_guard(("experimental_marts.mart_experiment_prompt_performance", "experimental_marts.mart_experiment_response_time", "statistics.descriptive_metrics")):
    st.stop()

perf = query("""select * from experimental_marts.mart_experiment_prompt_performance
               where experiment_id='prompt-study-500-v1' order by prompt_id""")
latency = query("""select prompt_id, timed_responses, mean_response_time_seconds,
                         p50_response_time_seconds, p95_response_time_seconds, p99_response_time_seconds
                  from experimental_marts.mart_experiment_response_time
                  where experiment_id='prompt-study-500-v1'""")
stats = metrics_for_run(PROMPT_RUN)
if perf.empty:
    st.warning("Aucun résultat expérimental n'est disponible.")
    st.stop()
prompt_options = perf.prompt_id.astype(str).tolist()
selected_prompts = st.multiselect(
    "Stratégies à comparer", prompt_options, default=prompt_options,
    format_func=lambda value: PROMPT_LABELS.get(value, value), key="prompt_strategy_filter",
)
if not selected_prompts:
    st.info("Sélectionnez au moins une stratégie pour afficher le tableau et les graphiques.")
    st.stop()
perf = perf.loc[perf.prompt_id.isin(selected_prompts)].copy()
latency = latency.loc[latency.prompt_id.isin(selected_prompts)].copy()

def get_metric(prompt: str, name: str):
    return metric_value(stats, name, f"prompt_id={prompt}")

rows = []
for _, r in perf.iterrows():
    prompt = r.prompt_id
    weighted = get_metric(prompt, "accuracy_weighted")
    raw = get_metric(prompt, "accuracy_raw")
    format_rate = get_metric(prompt, "format_compliance")
    baseline = get_metric(prompt, "random_baseline_weighted")
    times = latency.loc[latency.prompt_id.eq(prompt)]
    time = times.iloc[0] if not times.empty else None
    rows.append({
        "prompt_id": prompt,
        "Stratégie": PROMPT_LABELS.get(prompt, prompt),
        "Principe": PROMPT_EXPLANATIONS.get(prompt, ""),
        "correct": int(r.correct_responses),
        "n": int(r.saved_responses),
        "incorrect": int(r.saved_responses - r.correct_responses - r.technical_errors),
        "accuracy brute": float(raw.value) if raw is not None else float(r.raw_sample_accuracy),
        "accuracy pondérée": float(weighted.value) if weighted is not None else float(r.weighted_accuracy),
        "ci_low": float(weighted.ci_low) if weighted is not None and weighted.ci_low is not None else None,
        "ci_high": float(weighted.ci_high) if weighted is not None and weighted.ci_high is not None else None,
        "format": float(format_rate.value) if format_rate is not None else float(r.format_valid_responses / r.saved_responses),
        "baseline": float(baseline.value) if baseline is not None else float(r.theoretical_random_accuracy),
        "Confirmatoires": int(r.confirmatory_responses),
        "Erreurs techniques": int(r.technical_errors),
        "Latence moyenne (s)": float(time.mean_response_time_seconds) if time is not None else None,
        "P50 (s)": float(time.p50_response_time_seconds) if time is not None else None,
        "P95 (s)": float(time.p95_response_time_seconds) if time is not None else None,
        "P99 (s)": float(time.p99_response_time_seconds) if time is not None else None,
    })
view = pd.DataFrame(rows)
view["intervalle"] = view.apply(lambda r: f"{pct(r.ci_low)} – {pct(r.ci_high)}" if r.ci_low is not None else "N/D", axis=1)

chart = px.bar(
    view, x="Stratégie", y="accuracy pondérée", color="Stratégie",
    error_y=view["accuracy pondérée"] - view.ci_low,
    error_y_minus=view.ci_high - view["accuracy pondérée"],
    color_discrete_map={PROMPT_LABELS[k]: v for k, v in PROMPT_COLORS.items()},
    hover_data={"accuracy brute": ":.1%", "correct": True, "n": True, "format": ":.1%", "baseline": ":.1%"},
    labels={"accuracy pondérée": "Accuracy pondérée", "Stratégie": "Stratégie", "correct": "Bonnes réponses", "n": "Réponses", "accuracy brute": "Accuracy brute", "format": "Respect du format", "baseline": "Baseline aléatoire"},
    title="Accuracy pondérée avec IC stratifié à 95 %",
)
chart.add_hline(y=float(view.baseline.iloc[0]), line_dash="dash", line_color="#D69E2E", annotation_text=f"Baseline {pct(view.baseline.iloc[0], 2)}")
chart.update_yaxes(tickformat=".0%", range=[0, 1])
st.plotly_chart(layout_chart(chart, 430), width="stretch")

st.dataframe(
    view[["Stratégie", "Principe", "correct", "incorrect", "n", "accuracy brute", "accuracy pondérée", "intervalle", "format", "Confirmatoires", "Latence moyenne (s)", "P50 (s)", "P95 (s)", "P99 (s)", "Erreurs techniques"]],
    hide_index=True, width="stretch",
    column_config={
        "accuracy brute": st.column_config.NumberColumn(format="percent"),
        "accuracy pondérée": st.column_config.NumberColumn(format="percent"),
        "format": st.column_config.NumberColumn("Format valide", format="percent"),
        "Principe": st.column_config.TextColumn(width="large"),
    },
)
common_questions = int(query("""select count(distinct question_id) as n
                               from experimental_intermediate.int_experiment_results
                               where experiment_id='prompt-study-500-v1'""").iloc[0].n)
st.caption(f"Toutes les stratégies couvrent les mêmes {common_questions} identifiants. L'accuracy pondérée tient compte du plan stratifié catégorie × difficulté × type; les intervalles appliquent la correction de population finie.")
download_csv("Exporter les résultats de prompts (CSV)", view, "comparaison_prompts.csv", "prompt_results_csv")

if view.prompt_id.eq("letter_choice_v1").any() and (~view.prompt_id.eq("letter_choice_v1")).any():
    st.subheader("Écart par rapport au zero-shot")
    base = view.loc[view.prompt_id.eq("letter_choice_v1")].iloc[0]
    for _, r in view.loc[~view.prompt_id.eq("letter_choice_v1")].iterrows():
        st.write(f"**{r['Stratégie']} :** {100 * (r['accuracy pondérée'] - base['accuracy pondérée']):+.2f} points pondérés; {int(r.correct)} bonnes réponses contre {int(base.correct)} en zero-shot.")
elif not view.prompt_id.eq("letter_choice_v1").any():
    st.caption("Sélectionnez Zero-shot pour afficher les écarts appariés par rapport à cette référence.")

if view.prompt_id.eq("structured_json_v1").any():
    json_row = view.loc[view.prompt_id.eq("structured_json_v1")].iloc[0]
    st.subheader("JSON structuré · protocole strict")
    st.warning(
        f"Score officiel : {int(json_row.correct)}/{int(json_row.n)} ({pct(json_row['accuracy brute'])}); "
        f"respect du format : {pct(json_row['format'])}. Ces mesures n'incluent aucune récupération diagnostique."
    )
    diag_stats = metrics_for_run(JSON_RUN)
    diag = metric_value(diag_stats, "json_diagnostic_accuracy_weighted", "structured_json_v1")
    diag_raw = metric_value(diag_stats, "json_diagnostic_accuracy_all_500", "structured_json_v1")
    if diag is not None and diag_raw is not None:
        st.info(f"Diagnostic secondaire : {int(diag_raw.numerator)}/{int(diag_raw.denominator)} ({pct(diag_raw.value)}) sur le dénominateur complet; accuracy pondérée {pct(diag.value)} (IC 95 % {pct(diag.ci_low)}–{pct(diag.ci_high)}). Les réponses brutes et le score strict ne sont pas modifiés.")
    else:
        st.caption("Run diagnostique JSON non disponible : le score strict ci-dessus reste affiché.")
