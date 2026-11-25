import plotly.express as px
import streamlit as st

from dashboard.lib.common import database_guard, download_csv, layout_chart, page_header, pct
from dashboard.lib.statistics import (
    COMPLETE_RUN, JSON_RUN, PROMPT_RUN, exclusions_for_run, metrics_for_run,
    reference_run_status, tests_for_run,
)

page_header("Analyse statistique", "Runs finaux explicitement sélectionnés; les historiques append-only ne sont jamais additionnés.")
if not database_guard(("statistics.analysis_runs", "statistics.descriptive_metrics", "statistics.inferential_tests", "statistics.exclusion_counts")):
    st.stop()

run_info = reference_run_status()
valid_ids = set(run_info.analysis_id.astype(str)) if not run_info.empty else set()
labels = {
    COMPLETE_RUN: "Benchmark complet · Gemma 3 vs Gemma 4",
    PROMPT_RUN: "Prompts · tests stricts et pondérés",
    JSON_RUN: "Diagnostic JSON · analyse secondaire",
}
options = [rid for rid in (COMPLETE_RUN, PROMPT_RUN, JSON_RUN) if rid in valid_ids]
if not options:
    st.error("Les runs statistiques de référence n'ont pas été trouvés dans Gold.")
    st.stop()
selected = st.selectbox("Run de référence (aucune agrégation entre runs)", options, format_func=lambda x: labels.get(x, x), index=1 if PROMPT_RUN in options else 0)
info = run_info.loc[run_info.analysis_id.eq(selected)].iloc[0]
if bool(info.provisional):
    st.error("Ce run est marqué provisoire et ne peut pas être présenté comme résultat final.")
    st.stop()
st.caption(f"ID : `{selected}` · périmètre : {info.scope} · créé : {info.created_at}")

metrics = metrics_for_run(selected)
tests = tests_for_run(selected)
exclusions = exclusions_for_run(selected)
download_csv("Exporter les métriques du run choisi (CSV)", metrics, f"metriques_{selected}.csv", f"metrics_{selected}")

if selected == COMPLETE_RUN:
    wanted = metrics.loc[metrics.metric_name.isin(["accuracy_wilson_95", "random_baseline"])]
    st.subheader("Benchmark complet")
    table = wanted.copy()
    table["Libellé"] = table.metric_name.map({"accuracy_wilson_95": "Accuracy (IC Wilson indicatif)", "random_baseline": "Baseline aléatoire théorique"})
    table["Modèle / prompt"] = table.group_key.str.extract(r"model_name=([^|]+)\| prompt_id=(.*)$").agg(" · ".join, axis=1).str.strip()
    table["Valeur"] = table.value.map(lambda x: pct(x, 2))
    table["IC à 95 %"] = table.apply(lambda r: f"{pct(r.ci_low, 2)} – {pct(r.ci_high, 2)}" if r.ci_low is not None else "—", axis=1)
    st.dataframe(table[["Modèle / prompt", "Libellé", "Valeur", "IC à 95 %", "numerator", "denominator", "method"]], hide_index=True, width="stretch")
    full_accuracy = metrics.loc[metrics.metric_name.eq("accuracy_raw")]
    complete_questions = int(full_accuracy.denominator.max()) if not full_accuracy.empty else 0
    paired_n = int(tests.n_pairs.max()) if not tests.empty else 0
    g4_reasoning = metrics.loc[metrics.metric_name.eq("reasoning_tokens_sum") & metrics.group_key.astype(str).str.contains("Gemma-4-12b", regex=False)]
    g4_tokens = int(g4_reasoning.value.iloc[0]) if not g4_reasoning.empty and g4_reasoning.value.notna().any() else 0
    st.caption(f"Les IC Wilson sont indicatifs sous un modèle de répétition : les {complete_questions:,} questions sont ici un recensement. La comparaison appariée utilise {paired_n:,} paires; les réponses avec métadonnées de raisonnement non nulles sont exclues des tests, sans être retirées des descriptifs. Tokens de raisonnement Gemma 4 recensés : {g4_tokens}.".replace(",", " "))
else:
    metric_names = ["accuracy_weighted", "accuracy_raw", "accuracy_raw_confirmatory_subset"]
    if selected == JSON_RUN:
        metric_names += ["json_diagnostic_accuracy_weighted", "json_diagnostic_accuracy_all_500", "json_diagnostic_accuracy_interpretable"]
    plot = metrics.loc[metrics.metric_name.isin(metric_names)].copy()
    plot["prompt_id"] = plot.group_key.astype(str).str.extract(r"prompt_id=([^ |]+)")[0]
    plot["Indicateur"] = plot.metric_name.map({
        "accuracy_weighted": "Accuracy stricte pondérée",
        "accuracy_raw": "Accuracy stricte brute",
        "accuracy_raw_confirmatory_subset": "IC brut exploratoire",
        "json_diagnostic_accuracy_weighted": "JSON diagnostique pondérée",
        "json_diagnostic_accuracy_all_500": "JSON diagnostique · toutes réponses",
        "json_diagnostic_accuracy_interpretable": "JSON diagnostique · conditionnelle",
    })
    plot = plot.loc[plot.value.notna()]
    if not plot.empty:
        st.subheader("Estimations et intervalles disponibles")
        forest = plot.loc[plot.ci_low.notna() & plot.ci_high.notna()].copy()
        if not forest.empty:
            forest["label"] = forest.prompt_id.map({"letter_choice_v1": "Zero-shot", "few_shot_v1": "Few-shot", "expert_v1": "Expert", "structured_json_v1": "JSON strict"}) + " · " + forest["Indicateur"]
            chart = px.scatter(forest, x="value", y="label", error_x=forest.value - forest.ci_low, error_x_minus=forest.ci_high - forest.value, color="Indicateur", hover_data={"numerator": True, "denominator": True, "method": True}, labels={"value": "Estimation", "label": "Stratégie et mesure", "numerator": "Numérateur", "denominator": "Dénominateur", "method": "Méthode"}, title="Estimations avec IC à 95 %")
            chart.update_xaxes(tickformat=".0%", range=[0, 1])
            st.plotly_chart(layout_chart(chart, 420), width="stretch")
        display = plot[["prompt_id", "Indicateur", "value", "numerator", "denominator", "ci_low", "ci_high", "method"]].copy()
        display["value"] = display.value.map(pct)
        display["IC 95 %"] = display.apply(lambda r: f"{pct(r.ci_low)} – {pct(r.ci_high)}" if r.ci_low is not None else "—", axis=1)
        st.dataframe(display[["prompt_id", "Indicateur", "value", "numerator", "denominator", "IC 95 %", "method"]], hide_index=True, width="stretch")
    st.caption("Les estimations pondérées et leurs IC respectent le plan stratifié. Les résultats de McNemar et Cochran sont non pondérés et exploratoires; leur significativité ne remplace pas l'importance de l'écart en points.")

st.subheader("Tests appariés, Holm et tailles d'effet")
if tests.empty:
    st.info("Aucun test n'est enregistré pour ce run.")
else:
    test_view = tests.copy()
    test_view["différence (points) "] = test_view.apply(lambda r: f"{100*r.effect_value:+.2f}" if "difference" in str(r.effect_name) and r.effect_value is not None else "—", axis=1)
    test_view["IC différence (points)"] = test_view.apply(lambda r: f"[{100*r.effect_ci_low:+.2f}; {100*r.effect_ci_high:+.2f}]" if "difference" in str(r.effect_name) and r.effect_ci_low is not None else "—", axis=1)
    st.dataframe(
        test_view[["test_name", "group_key", "n_pairs", "p_value", "p_holm", "effect_name", "effect_value", "différence (points) ", "IC différence (points)"]],
        hide_index=True, width="stretch",
        column_config={"p_value": st.column_config.NumberColumn("p brute", format="%.3e"), "p_holm": st.column_config.NumberColumn("p Holm", format="%.3e"), "effect_value": st.column_config.NumberColumn("Taille d'effet", format="%.4f")},
    )
    download_csv("Exporter les tests de ce run (CSV)", test_view, f"tests_{selected}.csv", f"tests_{selected}")
    with st.expander("Détails des paires discordantes"):
        st.dataframe(test_view[["test_name", "group_key", "details"]], hide_index=True, width="stretch")

st.subheader("Exclusions et dénominateurs")
if exclusions.empty:
    st.caption("Aucune exclusion consignée pour ce run.")
else:
    st.dataframe(exclusions, hide_index=True, width="stretch", column_config={"excluded_count": "Exclusions", "denominator": "Dénominateur"})
