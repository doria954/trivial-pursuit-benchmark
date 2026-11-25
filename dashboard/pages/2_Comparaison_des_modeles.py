import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.lib.common import MODEL_COLORS, PROMPT_COLORS, PROMPT_LABELS, database_guard, download_csv, layout_chart, page_header, pct
from dashboard.lib.data import query
from dashboard.lib.statistics import COMPLETE_RUN, metric_value, metrics_for_run

page_header("Comparaison des modèles", "Comparaison appariée sur les mêmes questions, puis lecture par thèmes.")
if not database_guard(("marts.mart_model_performance", "marts.mart_category_performance", "marts.mart_difficulty_performance", "marts.mart_question_type")):
    st.stop()

models = query("select distinct model_name from marts.mart_model_performance order by model_name")["model_name"].tolist()
chosen = st.multiselect("Modèles", models, default=models, key="model_filter")
if not chosen:
    st.info("Sélectionnez au moins un modèle pour afficher les comparaisons.")
    st.stop()
params = tuple(chosen)
marks = ",".join("?" for _ in params)
overall = query(
    f"""select * from marts.mart_model_performance
        where prompt_id='letter_choice_v1' and model_name in ({marks}) order by model_name""", params,
)
baseline = metric_value(metrics_for_run(COMPLETE_RUN), "random_baseline")
cols = st.columns(max(1, len(overall)))
for col, (_, row) in zip(cols, overall.iterrows()):
    with col:
        st.metric(row.model_name, pct(row.accuracy, 2), help=f"Accuracy stricte : {int(row.correct_answers)} / {int(row.evaluated_questions)}")
        st.caption(f"{int(row.correct_answers)} bonnes · {int(row.incorrect_answers)} mauvaises sur {int(row.evaluated_questions)} · format valide {pct(row.format_compliance_rate)}")
        st.caption(f"Questions communes : {int(row.common_questions)} · baseline aléatoire : {pct(baseline.value, 2) if baseline is not None else 'N/D'}")
st.warning("Les modèles ne partagent pas le même environnement : Gemma 3 fonctionne localement, Gemma 4 via un runtime distant. La latence ne mesure donc pas uniquement l'effet du modèle.")
download_csv("Exporter les modèles sélectionnés (CSV)", overall, "comparaison_modeles.csv", "model_comparison_csv")

category_options = query("select distinct category from marts.mart_category_performance order by category")["category"].dropna().tolist()
category_filter = st.multiselect("Catégories à afficher", category_options, default=category_options, key="category_filter")

def grouped_chart(table: str, dimension: str, label: str):
    if not category_filter and dimension == "category":
        st.info("Aucune catégorie sélectionnée.")
        return
    where = f"model_name in ({marks}) and prompt_id='letter_choice_v1'"
    values = params
    if dimension == "category":
        if not category_filter:
            return
        cmarks = ",".join("?" for _ in category_filter)
        where += f" and {dimension} in ({cmarks})"
        values += tuple(category_filter)
    frame = query(
        f"select model_name,{dimension},accuracy,random_baseline_accuracy,accuracy_minus_random_baseline,correct_answers,evaluated_questions from marts.{table} where {where} order by {dimension},model_name",
        values,
    )
    if frame.empty:
        st.info(f"Aucun résultat pour {label.lower()}.")
        return
    chart = px.bar(
        frame, x="accuracy", y=dimension, color="model_name", barmode="group", orientation="h",
        color_discrete_map=MODEL_COLORS,
        hover_data={"correct_answers": True, "evaluated_questions": True, "random_baseline_accuracy": ":.1%", "accuracy_minus_random_baseline": ":.1%"},
        labels={"accuracy": "Accuracy stricte", dimension: label, "model_name": "Modèle", "correct_answers": "Bonnes réponses", "evaluated_questions": "Réponses évaluées", "random_baseline_accuracy": "Baseline aléatoire", "accuracy_minus_random_baseline": "Écart à la baseline (points %)"},
        title=f"Accuracy par {label.lower()}",
    )
    chart.update_xaxes(tickformat=".0%", range=[0, 1])
    st.plotly_chart(layout_chart(chart, max(330, 28 * len(frame[dimension].unique()))), width="stretch")
    frame["écart à la baseline (points %)"] = frame.accuracy_minus_random_baseline * 100
    metrics_table = frame[["model_name", dimension, "correct_answers", "evaluated_questions", "accuracy", "random_baseline_accuracy", "écart à la baseline (points %)"]]
    with st.expander(f"Dénominateurs et baseline par {label.lower()}"):
        st.dataframe(metrics_table, hide_index=True, width="stretch")
    if dimension == "category":
        pivot = frame.pivot(index=dimension, columns="model_name", values="accuracy")
        heat = go.Figure(go.Heatmap(z=pivot.values, x=pivot.columns, y=pivot.index, zmin=0, zmax=1, colorscale=[[0,"#251D3A"],[.5,"#315B86"],[1,"#45B8AC"]], colorbar={"title": "Accuracy"}, hovertemplate="%{y}<br>%{x}<br>%{z:.1%}<extra></extra>"))
        heat.update_layout(title="Heatmap des accuracies par catégorie", xaxis_title="Modèle", yaxis_title="Catégorie")
        st.plotly_chart(layout_chart(heat, max(360, 24 * len(pivot))), width="stretch")
        download_csv("Exporter les catégories filtrées (CSV)", metrics_table, "comparaison_categories.csv", "model_categories_csv")

left, right = st.columns(2)
with left:
    grouped_chart("mart_difficulty_performance", "difficulty", "Difficulté")
with right:
    grouped_chart("mart_question_type", "question_type", "Type de question")
grouped_chart("mart_category_performance", "category", "Catégorie")
if baseline is not None:
    st.caption(f"Baseline globale : moyenne de 1/k sur {int(baseline.denominator):,} questions. Les marts fournissent également une baseline recalculée pour chaque catégorie, difficulté et type.".replace(",", " "))
else:
    st.caption("La baseline aléatoire n'est pas disponible dans le run statistique de référence.")

st.divider()
st.subheader("Biais de position et sélection des lettres")
st.caption("La position correcte est reconstruite depuis les options du prompt réellement enregistré. L'accuracy reste stricte : toute réponse hors format est un échec et ne compte pas comme une lettre sélectionnée.")
position_scope = st.radio("Périmètre de l'analyse de position", ["Benchmarks principaux", "Stratégies expérimentales"], horizontal=True, key="position_scope")
if position_scope == "Benchmarks principaux":
    scope_clause = "analysis_scope='complete' and prompt_id='letter_choice_v1'"
    dimensions = query("select distinct category,difficulty,question_type from marts.mart_answer_position_performance where analysis_scope='complete' and prompt_id='letter_choice_v1'")
    scope_clause += f" and model_name in ({','.join('?' for _ in chosen)})"
    scope_values = list(chosen)
else:
    scope_clause = "analysis_scope='experiment' and experiment_id='prompt-study-500-v1'"
    dimensions = query("select distinct category,difficulty,question_type from marts.mart_answer_position_performance where analysis_scope='experiment' and experiment_id='prompt-study-500-v1'")
    strategy_options = query("select distinct prompt_id from marts.mart_answer_position_performance where analysis_scope='experiment' and experiment_id='prompt-study-500-v1' order by prompt_id")["prompt_id"].tolist()
    strategy_choice = st.multiselect("Stratégies", strategy_options, default=strategy_options, key="position_strategies")
    if not strategy_choice:
        st.info("Sélectionnez au moins une stratégie.")
        st.stop()
    scope_clause += f" and prompt_id in ({','.join('?' for _ in strategy_choice)})"
    scope_values = list(strategy_choice)
dc1, dc2, dc3 = st.columns(3)
with dc1:
    pos_categories = st.multiselect("Catégories", sorted(dimensions.category.dropna().unique().tolist()), key="position_categories")
with dc2:
    pos_difficulties = st.multiselect("Difficultés", sorted(dimensions.difficulty.dropna().unique().tolist()), key="position_difficulties")
with dc3:
    pos_types = st.multiselect("Types de question", sorted(dimensions.question_type.dropna().unique().tolist()), key="position_types")
filters = [scope_clause]
filter_values = list(scope_values)
for column, values in (("category", pos_categories), ("difficulty", pos_difficulties), ("question_type", pos_types)):
    if values:
        filters.append(f"{column} in ({','.join('?' for _ in values)})")
        filter_values.extend(values)
position_rows = query(
    "select * from marts.mart_answer_position_performance where " + " and ".join(filters),
    tuple(filter_values),
)
if position_rows.empty:
    st.info("Aucune réponse ne correspond aux filtres de position.")
else:
    legend = "model_name" if position_scope == "Benchmarks principaux" else "prompt_id"
    position_summary = position_rows.groupby([legend, "correct_position"], as_index=False).agg(
        correct_answers=("correct_answers", "sum"), completed_responses=("completed_responses", "sum"),
        invalid_format_answers=("invalid_format_answers", "sum"),
        selected_a=("selected_a", "sum"), selected_b=("selected_b", "sum"),
        selected_c=("selected_c", "sum"), selected_d=("selected_d", "sum"),
        represented_weight=("represented_weight", "sum"),
        weighted_accuracy_numerator=("weighted_accuracy", lambda s: (s * position_rows.loc[s.index, "represented_weight"]).sum()),
        weighted_baseline_numerator=("weighted_random_baseline", lambda s: (s * position_rows.loc[s.index, "represented_weight"]).sum()),
    )
    position_summary["accuracy"] = position_summary.correct_answers / position_summary.completed_responses
    position_summary["weighted_accuracy"] = position_summary.weighted_accuracy_numerator / position_summary.represented_weight
    position_summary["weighted_baseline"] = position_summary.weighted_baseline_numerator / position_summary.represented_weight
    position_summary["écart_baseline_pp"] = (position_summary.weighted_accuracy - position_summary.weighted_baseline) * 100
    pos_chart = px.bar(
        position_summary, x="correct_position", y="accuracy", color=legend, barmode="group",
        color_discrete_map=MODEL_COLORS if legend == "model_name" else {PROMPT_LABELS.get(k,k): v for k,v in PROMPT_COLORS.items()},
        custom_data=["correct_answers", "completed_responses", "invalid_format_answers"],
        labels={"correct_position":"Position de la bonne réponse", "accuracy":"Accuracy stricte", legend:"Modèle" if legend == "model_name" else "Stratégie"},
        title="Accuracy stricte selon la position de la bonne réponse",
    )
    pos_chart.update_xaxes(dtick=1)
    pos_chart.update_yaxes(tickformat=".0%", range=[0,1])
    pos_chart.update_traces(hovertemplate="Position %{x}<br>Accuracy %{y:.1%}<br>Bonnes réponses %{customdata[0]} / %{customdata[1]}<br>Formats invalides %{customdata[2]}<extra></extra>")
    st.plotly_chart(layout_chart(pos_chart, 390), width="stretch")
    correct_position_counts = position_rows.groupby([legend, "correct_position"], as_index=False).agg(
        réponses=("response_records", "sum"), poids_représenté=("represented_weight", "sum"),
    )
    dist_chart = px.bar(correct_position_counts, x="correct_position", y="réponses", color=legend, barmode="group",
                        color_discrete_map=MODEL_COLORS if legend == "model_name" else PROMPT_COLORS,
                        custom_data=["poids_représenté"],
                        labels={"correct_position":"Position de la bonne réponse", "réponses":"Nombre d'évaluations", legend:"Modèle" if legend == "model_name" else "Stratégie"},
                        title="Répartition des bonnes réponses selon leur position")
    dist_chart.update_xaxes(dtick=1)
    dist_chart.update_traces(hovertemplate="Position %{x}<br>Évaluations %{y}<br>Poids représenté %{customdata[0]:.1f}<extra></extra>")
    st.plotly_chart(layout_chart(dist_chart, 350), width="stretch")
    st.dataframe(position_summary[[legend, "correct_position", "correct_answers", "completed_responses", "accuracy", "weighted_accuracy", "weighted_baseline", "écart_baseline_pp", "invalid_format_answers"]], hide_index=True, width="stretch")
    selection = position_summary.melt(
        id_vars=[legend, "correct_position"], value_vars=["selected_a","selected_b","selected_c","selected_d"],
        var_name="lettre", value_name="sélections",
    )
    selection["lettre"] = selection.lettre.str[-1]
    sel_chart = px.bar(selection, x="lettre", y="sélections", color=legend, barmode="group",
                       labels={"lettre":"Lettre sélectionnée (format valide)", "sélections":"Nombre", legend:"Modèle" if legend=="model_name" else "Stratégie"},
                       title="Fréquence de sélection des lettres valides")
    st.plotly_chart(layout_chart(sel_chart, 340), width="stretch")
    download_csv("Exporter les indicateurs de position filtrés (CSV)", position_rows, "biais_position.csv", "position_bias_csv")
    st.caption("La baseline est la moyenne de 1/k sur les mêmes observations de chaque ligne. L'exactitude pondérée et son écart à la baseline sont distincts des comptes bruts; les sorties non conformes n'ont aucune lettre interprétée.")
