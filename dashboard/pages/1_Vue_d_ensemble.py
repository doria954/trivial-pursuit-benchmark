from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import pandas as pd
import streamlit as st

from dashboard.lib.common import (
    CHART_COLORS, MODEL_COLORS, PROMPT_COLORS, PROMPT_LABELS, database_guard,
    download_csv, layout_chart, number, pct, section_header,
)
from dashboard.lib.data import query
from dashboard.lib.statistics import COMPLETE_RUN, JSON_RUN, PROMPT_RUN, metric_value, metrics_for_run, tests_for_run

if not database_guard((
    "staging.stg_questions", "marts.mart_global_performance", "marts.mart_category_performance",
    "marts.mart_difficulty_performance", "marts.mart_response_time",
    "marts.mart_answer_position_performance",
    "experimental_marts.mart_experiment_prompt_performance",
    "experimental_marts.mart_experiment_response_time", "statistics.descriptive_metrics",
    "statistics.inferential_tests",
)):
    st.stop()

main = query("""select * from marts.mart_global_performance
               where prompt_id='letter_choice_v1' order by model_name""")
experiments = query("""select * from experimental_marts.mart_experiment_prompt_performance
                     where experiment_id='prompt-study-500-v1' order by prompt_id""")
if main.empty or experiments.empty:
    st.warning("Les tables Gold sont présentes, mais un périmètre ne contient aucune évaluation.")
    st.stop()
best_overall = main.sort_values("accuracy", ascending=False).iloc[0]

complete_metrics = metrics_for_run(COMPLETE_RUN)
prompt_metrics = metrics_for_run(PROMPT_RUN)
json_metrics = metrics_for_run(JSON_RUN)
complete_tests = tests_for_run(COMPLETE_RUN)
prompt_tests = tests_for_run(PROMPT_RUN)
json_tests = tests_for_run(JSON_RUN)

questions_total = int(query("select count(distinct question_id) as n from staging.stg_questions").iloc[0].n)
main_total = int(main.evaluated_questions.sum())
main_errors = int(main.technical_errors.sum())
experimental_total = int(experiments.saved_responses.sum())
question_categories = query("select count(distinct category) as n from staging.stg_questions").iloc[0].n
experiment_question_count = int(query("""select count(distinct question_id) as n
                                         from experimental_intermediate.int_experiment_results
                                         where experiment_id='prompt-study-500-v1'""").iloc[0].n)

st.markdown(
    """<section class="brand-hero">
      <div class="brand-eyebrow">DATA · IA · ÉVALUATION REPRODUCTIBLE</div>
      <div class="brand-title">Trivial AI — LLM Benchmark Analytics</div>
      <p class="brand-subtitle">Une lecture claire et vérifiable des performances des modèles, des stratégies de prompting et de leurs limites statistiques.</p>
    </section>""",
    unsafe_allow_html=True,
)
st.caption(f"Gold DuckDB · {number(questions_total)} questions distinctes · résultats principaux et expérimentaux présentés dans des périmètres séparés")

# Filtres locaux à l'accueil : ils modifient les graphiques comparatifs, pas le dénominateur des KPI globaux.
with st.expander("Personnaliser les comparaisons", expanded=False):
    c1, c2, c3 = st.columns(3)
    model_names = main.model_name.astype(str).tolist()
    category_values = query("select distinct category from marts.mart_category_performance order by category").category.dropna().astype(str).tolist()
    difficulty_values = query("select distinct difficulty from marts.mart_difficulty_performance order by difficulty").difficulty.dropna().astype(str).tolist()
    prompt_values = experiments.prompt_id.astype(str).tolist()
    selected_models = c1.multiselect("Modèles principaux", model_names, default=model_names, key="home_models")
    selected_categories = c2.multiselect("Catégories", category_values, default=category_values, key="home_categories")
    selected_difficulties = c3.multiselect("Difficultés", difficulty_values, default=difficulty_values, key="home_difficulties")
    selected_prompts = st.multiselect(
        "Stratégies expérimentales", prompt_values, default=prompt_values,
        format_func=lambda value: PROMPT_LABELS.get(value, value), key="home_prompts",
    )

if not selected_models:
    st.info("Sélectionnez au moins un modèle principal pour afficher les vues de comparaison.")
if not selected_prompts:
    st.info("Sélectionnez une stratégie pour afficher les résultats expérimentaux.")

main_params = tuple(selected_models)
main_in = ",".join("?" for _ in main_params) or "NULL"
model_view = query(
    f"""select * from marts.mart_global_performance
        where prompt_id='letter_choice_v1' and model_name in ({main_in}) order by model_name""",
    main_params,
) if main_params else main.iloc[0:0]

baseline_row = metric_value(complete_metrics, "random_baseline")
baseline = float(baseline_row.value) if baseline_row is not None else None
gemma4 = main.loc[main.model_name.eq("Gemma-4-12b")]
gemma4_accuracy = float(gemma4.iloc[0].accuracy) if not gemma4.empty else None
gemma4_format = float(gemma4.iloc[0].format_compliance_rate) if not gemma4.empty else None
gemma4_latency_frame = query("""select timed_responses, mean_response_time_seconds from marts.mart_response_time
                                where model_name='Gemma-4-12b' and prompt_id='letter_choice_v1'""")
gemma4_latency = float(gemma4_latency_frame.iloc[0].mean_response_time_seconds) if not gemma4_latency_frame.empty else None
gemma4_timed_count = int(gemma4_latency_frame.iloc[0].timed_responses) if not gemma4_latency_frame.empty else 0
overview_kpis = [
    ("🧠 Questions", number(questions_total), "Identifiants uniques disponibles dans Silver/Gold."),
    ("📦 Évaluations", number(main_total + experimental_total), f"{number(main_total)} principales + {number(experimental_total)} expérimentales; ce total ne représente pas des questions distinctes."),
    ("🤖 Modèles", number(main.model_name.nunique()), "Modèles comparés dans le benchmark complet."),
    ("✨ Stratégies", number(experiments.prompt_id.nunique()), "Stratégies dans l'expérience de prompt."),
    ("🏆 Accuracy Gemma 4", pct(gemma4_accuracy, 2), f"Résultat strict sur les {number(questions_total)} questions du benchmark complet."),
    ("🎯 Baseline aléatoire", pct(baseline, 2) if baseline is not None else "N/D", f"Moyenne de 1/k selon les choix sur {number(baseline_row.denominator if baseline_row is not None else None)} questions."),
    ("✅ Format Gemma 4", pct(gemma4_format, 2), f"Proportion au bon format parmi {number(gemma4.iloc[0].completed_responses if not gemma4.empty else None)} réponses terminées."),
    ("⚡ Latence Gemma 4", f"{number(gemma4_latency, 2)} s" if gemma4_latency is not None else "N/D", f"Moyenne mesurée sur {number(gemma4_timed_count)} durées côté client."),
]
for start in (0, 4):
    for col, (label, value, help_text) in zip(st.columns(4), overview_kpis[start:start + 4]):
        with col:
            st.metric(label, value, help=help_text)

section_header("Benchmarks principaux", f"{number(questions_total)} questions par modèle · {number(main_errors)} erreur(s) technique(s) dans Gold")
left, right = st.columns([1.45, 1])
with left:
    if not model_view.empty:
        chart = px.bar(
            model_view, x="model_name", y="accuracy", color="model_name", text="accuracy",
            color_discrete_map=MODEL_COLORS,
            custom_data=["correct_answers", "incorrect_answers", "evaluated_questions", "format_compliance_rate", "dataset_coverage_rate"],
            labels={"model_name": "Modèle", "accuracy": "Accuracy stricte"},
            title="Accuracy stricte et baseline aléatoire",
        )
        chart.update_traces(texttemplate="%{y:.1%}", textposition="outside", hovertemplate="%{x}<br>Accuracy: %{y:.2%}<br>Correctes: %{customdata[0]}<br>Incorrectes: %{customdata[1]}<br>Évaluées: %{customdata[2]}<br>Format valide: %{customdata[3]:.2%}<br>Couverture: %{customdata[4]:.2%}<extra></extra>")
        if baseline is not None:
            chart.add_hline(y=baseline, line_dash="dash", line_color="#F4B942", annotation_text=f"Hasard · {pct(baseline, 2)}", annotation_position="bottom right")
        chart.update_yaxes(tickformat=".0%", range=[0, 1])
        st.plotly_chart(layout_chart(chart, 390), width="stretch", key="home_model_accuracy")
        download_csv("Télécharger les résultats filtrés (CSV)", model_view, "benchmark_modeles_gold.csv", "home_models_csv")
    else:
        st.info("Aucun modèle sélectionné.")
with right:
    if not model_view.empty:
        radar = go.Figure()
        dimensions = ["Accuracy", "Respect du format", "Couverture", "Fiabilité technique"]
        for _, row in model_view.iterrows():
            reliability = 1.0 - float(row.technical_error_rate or 0)
            scores = [float(row.accuracy), float(row.format_compliance_rate), float(row.dataset_coverage_rate), reliability]
            radar.add_trace(go.Scatterpolar(
                r=scores + scores[:1], theta=dimensions + dimensions[:1], fill="toself", name=row.model_name,
                line={"color": MODEL_COLORS.get(row.model_name, CHART_COLORS[0]), "width": 2}, opacity=.78,
                hovertemplate="%{theta}: %{r:.2%}<extra>%{fullData.name}</extra>",
            ))
        radar.update_layout(title="Profil de performance par dimension", polar={"radialaxis": {"visible": True, "range": [0, 1], "tickformat": ".0%", "gridcolor": "#344B64", "linecolor": "#344B64"}, "bgcolor": "rgba(0,0,0,0)"})
        st.plotly_chart(layout_chart(radar, 390), width="stretch", key="home_radar")
st.caption("Gemma 3 est exécuté localement avec Ollama; Gemma 4 utilise un runtime distant. Leurs temps et conditions d'exécution ne sont pas directement équivalents.")

section_header("Les résultats couvrent-ils tous les sujets ?", f"{number(question_categories)} catégories")
category_params = tuple(selected_models)
category_in = ",".join("?" for _ in category_params) or "NULL"
cat_params = category_params
cat_where = f"model_name in ({category_in}) and prompt_id='letter_choice_v1'"
if selected_categories and len(selected_categories) < len(category_values):
    category_marks = ",".join("?" for _ in selected_categories)
    cat_where += f" and category in ({category_marks})"
    cat_params += tuple(selected_categories)
elif not selected_categories:
    cat_where += " and 1=0"
cat = query(f"""select category, model_name, accuracy, correct_answers, evaluated_questions
                 from marts.mart_category_performance where {cat_where} order by category, model_name""", cat_params) if selected_models else model_view
if not cat.empty:
    pivot = cat.pivot(index="category", columns="model_name", values="accuracy")
    count_pivot = cat.pivot(index="category", columns="model_name", values="evaluated_questions")
    heat = go.Figure(go.Heatmap(
        z=pivot.values, x=pivot.columns.tolist(), y=pivot.index.tolist(), zmin=0, zmax=1,
        colorscale=[[0, "#251D3A"], [.35, "#315B86"], [.7, "#397F99"], [1, "#55C2AE"]],
        colorbar={"title": "Accuracy", "tickformat": ".0%"},
        customdata=count_pivot.values,
        hovertemplate="%{y}<br>%{x}<br>Accuracy: %{z:.1%}<br>Questions: %{customdata}<extra></extra>",
    ))
    heat.update_layout(title="Accuracy par catégorie et modèle · survolez les cases pour voir l’effectif", xaxis_title="Modèle", yaxis_title="Catégorie")
    st.plotly_chart(layout_chart(heat, max(450, 24 * len(pivot))), width="stretch", key="home_category_heatmap")
    download_csv("Exporter la heatmap filtrée en CSV", cat, "performances_categories_gold.csv", "home_category_csv")
else:
    st.info("Aucun résultat pour les filtres de catégories et de modèles choisis.")

diff_params = tuple(selected_models)
diff_in = ",".join("?" for _ in diff_params) or "NULL"
diff_where = f"model_name in ({diff_in}) and prompt_id='letter_choice_v1'"
if selected_difficulties and len(selected_difficulties) < len(difficulty_values):
    marks = ",".join("?" for _ in selected_difficulties)
    diff_where += f" and difficulty in ({marks})"
    diff_params += tuple(selected_difficulties)
elif not selected_difficulties:
    diff_where += " and 1=0"
difficulty = query(f"select difficulty,model_name,accuracy,correct_answers,evaluated_questions from marts.mart_difficulty_performance where {diff_where} order by difficulty,model_name", diff_params) if selected_models else model_view
col_left, col_right = st.columns([1.15, .85])
with col_left:
    if not difficulty.empty:
        chart = px.bar(difficulty, x="difficulty", y="accuracy", color="model_name", barmode="group", color_discrete_map=MODEL_COLORS,
                       custom_data=["correct_answers", "evaluated_questions"], labels={"difficulty": "Difficulté", "accuracy": "Accuracy", "model_name": "Modèle"}, title="Résultats selon la difficulté")
        chart.update_traces(hovertemplate="%{x}<br>%{fullData.name}<br>Accuracy %{y:.1%}<br>Correctes %{customdata[0]} / %{customdata[1]}<extra></extra>")
        chart.update_yaxes(tickformat=".0%", range=[0, 1])
        st.plotly_chart(layout_chart(chart, 350), width="stretch", key="home_difficulty")
    else:
        st.info("Aucune difficulté sélectionnée.")
with col_right:
    st.markdown("**Répartition des réponses correctes et incorrectes**")
    donut_cols = st.columns(max(1, len(model_view)))
    for col, (_, row) in zip(donut_cols, model_view.iterrows()):
        with col:
            pie = go.Figure(go.Pie(
                labels=["Correctes", "Incorrectes"], values=[row.correct_answers, row.incorrect_answers],
                hole=.68, sort=False, marker={"colors": [MODEL_COLORS.get(row.model_name, "#45B8AC"), "#4A5970"]},
                customdata=[row.evaluated_questions, row.model_name],
                hovertemplate="%{label}: %{value} (%{percent})<br>Sur %{customdata[0]} · %{customdata[1]}<extra></extra>",
            ))
            pie.update_layout(title=f"{row.model_name}<br><sup>{int(row.evaluated_questions)} réponses</sup>", showlegend=True)
            st.plotly_chart(layout_chart(pie, 320), width="stretch", key=f"home_donut_{row.model_name}")
st.caption("Les réponses au format invalide restent incorrectes dans la mesure stricte. Les erreurs techniques sont affichées séparément dans les tables Gold.")

section_header("Prompt engineering", f"Échantillon stratifié · {number(experiment_question_count)} questions communes · Gemma-4-12b")
prompt_frame = experiments.loc[experiments.prompt_id.isin(selected_prompts)].copy() if selected_prompts else experiments.iloc[0:0].copy()
if not prompt_frame.empty:
    ci_rows = []
    for prompt_id in prompt_frame.prompt_id:
        row = metric_value(prompt_metrics, "accuracy_weighted", f"prompt_id={prompt_id}")
        ci_rows.append({"prompt_id": prompt_id, "ci_low": row.ci_low if row is not None else None, "ci_high": row.ci_high if row is not None else None})
    prompt_frame = prompt_frame.merge(pd.DataFrame(ci_rows), on="prompt_id", how="left")
    prompt_frame["strategy"] = prompt_frame.prompt_id.map(PROMPT_LABELS)
    prompt_frame["accuracy_ci_plus"] = prompt_frame.weighted_accuracy - prompt_frame.ci_low
    prompt_frame["accuracy_ci_minus"] = prompt_frame.ci_high - prompt_frame.weighted_accuracy
    chart = px.bar(
        prompt_frame, x="strategy", y="weighted_accuracy", color="strategy", barmode="group",
        error_y="accuracy_ci_plus", error_y_minus="accuracy_ci_minus",
        color_discrete_map={PROMPT_LABELS[k]: v for k, v in PROMPT_COLORS.items()},
        custom_data=["raw_sample_accuracy", "correct_responses", "saved_responses", "format_valid_responses", "theoretical_random_accuracy"],
        labels={"strategy": "Stratégie", "weighted_accuracy": "Accuracy pondérée"}, title="Comparaison des stratégies avec IC stratifié à 95 %",
    )
    chart.update_traces(hovertemplate="%{x}<br>Pondérée %{y:.1%}<br>Brute %{customdata[0]:.1%}<br>Correctes %{customdata[1]}/%{customdata[2]}<br>Format valide %{customdata[3]}/%{customdata[2]}<br>Hasard %{customdata[4]:.1%}<extra></extra>")
    chart.update_yaxes(tickformat=".0%", range=[0, 1])
    if not prompt_frame.empty:
        chart.add_hline(y=float(prompt_frame.theoretical_random_accuracy.iloc[0]), line_dash="dash", line_color="#F4B942", annotation_text="Hasard pondéré")
    st.plotly_chart(layout_chart(chart, 410), width="stretch", key="home_prompt_comparison")
    display_prompt = prompt_frame[["prompt_id", "correct_responses", "saved_responses", "raw_sample_accuracy", "weighted_accuracy", "ci_low", "ci_high", "format_valid_responses", "theoretical_random_accuracy"]].copy()
    download_csv("Exporter les stratégies sélectionnées en CSV", display_prompt, "performances_prompts_gold.csv", "home_prompts_csv")
else:
    st.info("Sélectionnez une stratégie expérimentale pour afficher cette comparaison.")

section_header("Performance technique", "Temps mesurés côté client · distributions issues des réponses Gold")
latency_main = query("""select model_name, floor(response_time_seconds*2)/2 as bin_seconds, count(*) as n
                       from intermediate.int_benchmark_results
                       where prompt_id='letter_choice_v1' and response_time_seconds is not null
                       group by model_name, bin_seconds order by model_name, bin_seconds""")
if selected_models:
    latency_main = latency_main.loc[latency_main.model_name.isin(selected_models)]
latency_exp = query("""select prompt_id, floor(response_time_seconds*2)/2 as bin_seconds, count(*) as n
                      from experimental_intermediate.int_experiment_results
                      where experiment_id='prompt-study-500-v1' and response_time_seconds is not null
                      group by prompt_id, bin_seconds order by prompt_id, bin_seconds""")
if selected_prompts:
    latency_exp = latency_exp.loc[latency_exp.prompt_id.isin(selected_prompts)]
time_left, time_right = st.columns(2)
with time_left:
    if not latency_main.empty:
        chart = px.line(latency_main, x="bin_seconds", y="n", color="model_name", markers=True, color_discrete_map=MODEL_COLORS,
                        labels={"bin_seconds": "Latence (s), pas de 0,5 s", "n": "Réponses", "model_name": "Modèle"}, title="Distribution · benchmarks complets")
        st.plotly_chart(layout_chart(chart, 350), width="stretch", key="home_latency_main")
    else:
        st.info("Aucune durée disponible pour les filtres choisis.")
with time_right:
    if not latency_exp.empty:
        latency_exp["strategy"] = latency_exp.prompt_id.map(PROMPT_LABELS)
        chart = px.line(latency_exp, x="bin_seconds", y="n", color="strategy", markers=True,
                        color_discrete_map={PROMPT_LABELS[k]: v for k, v in PROMPT_COLORS.items()},
                        labels={"bin_seconds": "Latence (s), pas de 0,5 s", "n": "Réponses", "strategy": "Stratégie"}, title="Distribution · expériences de prompt")
        st.plotly_chart(layout_chart(chart, 350), width="stretch", key="home_latency_exp")
    else:
        st.info("Aucune durée expérimentale pour les filtres choisis.")
st.caption("Gemma 3 est local et Gemma 4 distant. Latences influencées par machine, runtime, réseau et concurrence; les deux panels ne sont pas directement comparables.")

section_header("Biais de position", "Ordres reconstruits depuis les prompts · accuracy stricte et choix A–D valides")
position_type = st.selectbox(
    "Type de question pour les positions",
    ["Tous", "multiple", "boolean"],
    format_func=lambda value: {"Tous": "Tous les types", "multiple": "QCM", "boolean": "Vrai / faux"}[value],
    key="home_position_type",
)

def position_summary(scope: str) -> pd.DataFrame:
    if scope == "complete" and not selected_models:
        return pd.DataFrame()
    if scope == "experiment" and not selected_prompts:
        return pd.DataFrame()
    filters = ["analysis_scope = ?"]
    values: list[object] = [scope]
    if scope == "complete":
        filters.append("prompt_id = 'letter_choice_v1'")
        marks = ",".join("?" for _ in selected_models)
        filters.append(f"model_name in ({marks})")
        values.extend(selected_models)
    else:
        filters.append("experiment_id = 'prompt-study-500-v1'")
        marks = ",".join("?" for _ in selected_prompts)
        filters.append(f"prompt_id in ({marks})")
        values.extend(selected_prompts)
    for column, selected in (("category", selected_categories), ("difficulty", selected_difficulties)):
        if not selected:
            return pd.DataFrame()
        marks = ",".join("?" for _ in selected)
        filters.append(f"{column} in ({marks})")
        values.extend(selected)
    if position_type != "Tous":
        filters.append("question_type = ?")
        values.append(position_type)
    return query(
        f"""select case when analysis_scope='complete' then model_name else prompt_id end as series,
                   correct_position,
                   sum(response_records) as position_responses,
                   sum(completed_responses) as completed_responses,
                   sum(correct_answers) as correct_answers,
                   sum(invalid_format_answers) as invalid_format_answers,
                   sum(selected_a) as selected_a, sum(selected_b) as selected_b,
                   sum(selected_c) as selected_c, sum(selected_d) as selected_d,
                   sum(represented_weight) as represented_weight,
                   sum(weighted_accuracy * represented_weight)
                     / nullif(sum(represented_weight), 0) as weighted_accuracy,
                   sum(weighted_random_baseline * represented_weight)
                     / nullif(sum(represented_weight), 0) as weighted_baseline
            from marts.mart_answer_position_performance
            where {' and '.join(filters)}
            group by series, correct_position order by series, correct_position""",
        tuple(values),
    )

complete_position = position_summary("complete")
prompt_position = position_summary("experiment")
position_left, position_right = st.columns(2)
for column, frame, scope, heading, color_map in (
    (position_left, complete_position, "complete", "Benchmarks principaux", MODEL_COLORS),
    (position_right, prompt_position, "experiment", "Stratégies expérimentales", PROMPT_COLORS),
):
    with column:
        st.markdown(f"**{heading}**")
        if frame.empty:
            st.info("Aucune ligne ne correspond aux filtres choisis.")
            continue
        frame["accuracy_stricte"] = frame.correct_answers / frame.completed_responses
        frame["écart_baseline_pp"] = (frame.weighted_accuracy - frame.weighted_baseline) * 100
        chart = px.bar(
            frame, x="correct_position", y="accuracy_stricte", color="series", barmode="group",
            color_discrete_map=color_map,
            custom_data=["correct_answers", "completed_responses", "invalid_format_answers", "weighted_baseline", "écart_baseline_pp"],
            labels={"correct_position":"Position correcte", "accuracy_stricte":"Accuracy stricte", "series":"Modèle" if scope=="complete" else "Stratégie"},
            title="Accuracy stricte selon la position de la bonne réponse",
        )
        chart.update_xaxes(dtick=1)
        chart.update_yaxes(tickformat=".0%", range=[0,1])
        chart.update_traces(hovertemplate="Position %{x}<br>Accuracy %{y:.1%}<br>Correctes %{customdata[0]}/%{customdata[1]}<br>Formats invalides %{customdata[2]}<br>Baseline pondérée %{customdata[3]:.1%}<br>Écart pondéré %{customdata[4]:+.2f} points<extra></extra>")
        st.plotly_chart(layout_chart(chart, 330), width="stretch", key=f"home_position_accuracy_{scope}")
        position_counts = frame[["series", "correct_position", "position_responses"]]
        count_chart = px.bar(
            position_counts, x="correct_position", y="position_responses", color="series", barmode="group",
            color_discrete_map=color_map,
            labels={"correct_position":"Position correcte", "position_responses":"Évaluations", "series":"Modèle" if scope=="complete" else "Stratégie"},
            title="Distribution des positions correctes",
        )
        count_chart.update_xaxes(dtick=1)
        st.plotly_chart(layout_chart(count_chart, 300), width="stretch", key=f"home_position_counts_{scope}")
        letter_counts = frame.groupby("series", as_index=False)[["selected_a","selected_b","selected_c","selected_d"]].sum()
        letter_counts = letter_counts.melt(id_vars="series", var_name="letter", value_name="sélections")
        letter_counts["letter"] = letter_counts.letter.str[-1]
        letter_chart = px.bar(
            letter_counts, x="letter", y="sélections", color="series", barmode="group",
            color_discrete_map=color_map,
            labels={"letter":"Lettre valide sélectionnée", "sélections":"Sélections", "series":"Modèle" if scope=="complete" else "Stratégie"},
            title="Fréquence des lettres sélectionnées",
        )
        st.plotly_chart(layout_chart(letter_chart, 300), width="stretch", key=f"home_position_letters_{scope}")
        st.caption("Les sorties hors format restent des erreurs strictes et sont comptées séparément; elles ne deviennent pas des sélections A–D.")

section_header("Synthèse statistique", "Runs de référence choisis par identifiant · aucune addition de l’historique")
main_test = complete_tests.loc[complete_tests.test_name.eq("mcnemar_exact_unweighted_exploratory")]
prompt_mcnemar = prompt_tests.loc[prompt_tests.test_name.eq("mcnemar_exact_unweighted_exploratory")]
cochran = prompt_tests.loc[prompt_tests.test_name.eq("cochran_q_unweighted_exploratory")]
stat_cols = st.columns(3)
if not main_test.empty:
    row = main_test.iloc[0]
    reasoning_tokens = metric_value(complete_metrics, "reasoning_tokens_sum", "Gemma-4-12b")
    reasoning_total = int(reasoning_tokens.value) if reasoning_tokens is not None and reasoning_tokens.value is not None else 0
    stat_cols[0].metric("McNemar · Gemma 4 vs Gemma 3", f"p = {float(row.p_value):.2e}", help=f"Comparaison appariée non pondérée, exploratoire; les réponses avec thinking non nul sont exclues des tests ({reasoning_total} token(s) recensés dans Gold).")
    stat_cols[0].caption(f"{int(row.n_pairs):,} paires · écart apparié {100*float(row.effect_value):+.2f} points · IC [{100*float(row.effect_ci_low):+.2f}; {100*float(row.effect_ci_high):+.2f}]".replace(",", " "))
if not cochran.empty:
    row = cochran.iloc[0]
    stat_cols[1].metric("Q de Cochran · prompts", f"p = {float(row.p_value):.2e}", help="Test global non pondéré et exploratoire pour l’échantillon stratifié disproportionné.")
    stat_cols[1].caption(f"{int(row.n_pairs):,} paires complètes · étendue pondérée {100*float(row.effect_value):.2f} points")
json_pair = json_tests.loc[json_tests.test_name.eq("mcnemar_json_diagnostic_unweighted_exploratory")]
if not json_pair.empty:
    row = json_pair.loc[json_pair.group_key.astype(str).str.contains("letter_choice_v1 vs structured_json_v1", regex=False)]
    if not row.empty:
        row = row.iloc[0]
        stat_cols[2].metric("JSON diagnostique · McNemar", f"p Holm = {float(row.p_holm):.2e}", help="Analyse secondaire après récupération mécanique des réponses interprétables; le score JSON strict reste officiel.")
        stat_cols[2].caption(f"Écart pondéré zero-shot − JSON diagnostique : {100*float(row.effect_value):+.2f} points")

forest_rows = []
for frame, family in ((main_test, "Modèles · strict"), (prompt_mcnemar, "Prompts · strict")):
    for _, row in frame.iterrows():
        forest_rows.append({"Comparaison": str(row.group_key).replace("model=Gemma-4-12b; ", "").replace("Gemma-4-12b vs gemma3:1b; prompt=", "Gemma 4 vs Gemma 3 · "), "Famille": family, "Effet": row.effect_value, "low": row.effect_ci_low, "high": row.effect_ci_high, "p_holm": row.p_holm})
if forest_rows:
    forest = pd.DataFrame(forest_rows)
    chart = px.scatter(forest, x="Effet", y="Comparaison", color="Famille", error_x=forest.Effet-forest.low, error_x_minus=forest.high-forest.Effet,
                       hover_data={"p_holm": ":.3e"}, color_discrete_sequence=["#58A6FF", "#9B8AFB"],
                       labels={"Effet": "Différence appariée pondérée (proportion)", "Comparaison": "Comparaison", "p_holm": "p Holm"}, title="Taille d’effet et intervalle de confiance à 95 %")
    chart.add_vline(x=0, line_dash="dash", line_color="#F4B942")
    chart.update_xaxes(tickformat=".0%")
    st.plotly_chart(layout_chart(chart, max(340, 42 * len(forest))), width="stretch", key="home_effects")
st.caption("Les p-values de McNemar et Cochran sont non pondérées et exploratoires. Les différences et IC appariés pondérés tiennent compte du plan stratifié; significativité et importance pratique sont deux notions distinctes.")

section_header("Diagnostic JSON", "Strict initial et récupération secondaire présentés côte à côte, sans réécrire les réponses")
strict_json = metric_value(json_metrics, "accuracy_raw", "structured_json_v1")
strict_format = metric_value(json_metrics, "format_compliance", "structured_json_v1")
diagnostic = metric_value(json_metrics, "json_diagnostic_accuracy_all_500", "structured_json_v1")
diagnostic_weighted = metric_value(json_metrics, "json_diagnostic_accuracy_weighted", "structured_json_v1")
conditional = metric_value(json_metrics, "json_diagnostic_accuracy_interpretable", "structured_json_v1")
recovered = metric_value(json_metrics, "json_diagnostic_recovered_invalid_responses", "structured_json_v1")
recovered_correct = metric_value(json_metrics, "json_diagnostic_recovered_correct_responses", "structured_json_v1")
uninterpretable = metric_value(json_metrics, "json_diagnostic_uninterpretable_invalid_responses", "structured_json_v1")
json_left, json_right = st.columns([1.1, .9])
with json_left:
    json_values = []
    for label, row in (("Accuracy stricte", strict_json), ("Diagnostic · dénominateur complet", diagnostic), ("Conditionnelle / interprétables", conditional)):
        if row is not None:
            json_values.append({"Mesure": label, "Accuracy": float(row.value), "Dénominateur": int(row.denominator), "Réussites": int(row.numerator)})
    if json_values:
        json_plot = pd.DataFrame(json_values)
        chart = px.bar(json_plot, x="Mesure", y="Accuracy", color="Mesure", color_discrete_sequence=["#F07878", "#45B8AC", "#9B8AFB"],
                       custom_data=["Réussites", "Dénominateur"], labels={"Accuracy": "Proportion", "Mesure": "Mesure"}, title="Scores JSON · dénominateur explicite")
        chart.update_traces(hovertemplate="%{x}: %{y:.2%}<br>%{customdata[0]} / %{customdata[1]}<extra></extra>")
        chart.update_yaxes(tickformat=".0%", range=[0, 1])
        st.plotly_chart(layout_chart(chart, 330), width="stretch", key="home_json_scores")
with json_right:
    if all(row is not None for row in (strict_json, strict_format, diagnostic, diagnostic_weighted, conditional, recovered, recovered_correct, uninterpretable)):
        st.metric("JSON strict", f"{int(strict_json.numerator)}/{int(strict_json.denominator)} · {pct(strict_json.value)}", help="Score initial; format non conforme compté incorrect.")
        st.metric("JSON diagnostique pondéré", f"{pct(diagnostic_weighted.value)} · IC [{pct(diagnostic_weighted.ci_low)}; {pct(diagnostic_weighted.ci_high)}]", help="Analyse secondaire pondérée par strates.")
        st.caption(f"Format valide : {int(strict_format.numerator)}/{int(strict_format.denominator)} ({pct(strict_format.value)}). Réponses récupérables : {int(recovered.value)}; correctes parmi elles : {int(recovered_correct.value)}; ininterprétables : {int(uninterpretable.value)}.")
        st.warning(f"La précision conditionnelle {pct(conditional.value)} repose sur {int(conditional.numerator)}/{int(conditional.denominator)} réponses interprétables et peut être affectée par un biais de sélection.")
    else:
        st.info("Le run diagnostique JSON ou certaines métriques ne sont pas disponibles dans Gold.")

section_header("Conclusions scientifiques", "Synthèse générée depuis les métriques et tests Gold sélectionnés")
model3 = main.loc[main.model_name.eq("gemma3:1b")]
model4 = main.loc[main.model_name.eq("Gemma-4-12b")]
if not model3.empty and not model4.empty:
    diff_points = 100 * (float(model4.iloc[0].accuracy) - float(model3.iloc[0].accuracy))
    best_prompt = experiments.sort_values("weighted_accuracy", ascending=False).iloc[0]
    json_exp = experiments.loc[experiments.prompt_id.eq("structured_json_v1")].iloc[0]
    zero_exp = experiments.loc[experiments.prompt_id.eq("letter_choice_v1")].iloc[0]
    pval = float(main_test.iloc[0].p_value) if not main_test.empty else float("nan")
    core_prompt_tests = prompt_mcnemar.loc[~prompt_mcnemar.group_key.astype(str).str.contains("structured_json_v1", regex=False)]
    if not core_prompt_tests.empty and core_prompt_tests.p_holm.notna().all() and (core_prompt_tests.p_holm >= .05).all():
        prompt_test_summary = "Les comparaisons appariées corrigées par Holm ne détectent pas de différence statistique entre zero-shot, few-shot et expert au seuil de 5 %"
    elif not core_prompt_tests.empty:
        prompt_test_summary = "Au moins une comparaison appariée corrigée par Holm entre zero-shot, few-shot et expert passe le seuil de 5 %"
    else:
        prompt_test_summary = "Les tests appariés entre les trois stratégies de référence ne sont pas disponibles"
    conclusion = (
        f"- Sur le benchmark recensé, **{best_overall.model_name}** est en tête avec {pct(best_overall.accuracy, 2)} d’accuracy stricte. "
        f"L’écart Gemma 4 − Gemma 3 est de **{diff_points:+.2f} points**; le test apparié de McNemar donne p = {pval:.2e}, avec les réserves sur les conditions d’exécution.\n"
        f"- Dans l’échantillon de prompt, **{PROMPT_LABELS.get(best_prompt.prompt_id, best_prompt.prompt_id)}** a la plus haute accuracy pondérée ({pct(best_prompt.weighted_accuracy, 2)}). "
        f"{prompt_test_summary}; le JSON strict est à {pct(json_exp.raw_sample_accuracy)} contre {pct(zero_exp.raw_sample_accuracy)} en zero-shot.\n"
        f"- Le format JSON strict n’est valide que dans {int(json_exp.format_valid_responses)}/{int(json_exp.saved_responses)} réponses. La récupération diagnostique augmente le score mesuré, mais ne change pas l’évaluation officielle et ne lève pas le risque de biais de sélection."
    )
    st.markdown(conclusion)
st.caption("Les IC du benchmark complet sont indicatifs sous un modèle de répétition. Les tests expérimentaux non pondérés sont exploratoires; voir les pages détaillées pour les effectifs, exclusions et méthodes.")
