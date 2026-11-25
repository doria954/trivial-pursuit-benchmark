"""Identité visuelle et composants partagés des pages Streamlit."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.lib.data import DB_PATH, available_tables, latest_evaluation_date

MODEL_COLORS = {"gemma3:1b": "#58A6FF", "Gemma-4-12b": "#F4B942"}
PROMPT_COLORS = {
    "letter_choice_v1": "#45B8AC",
    "few_shot_v1": "#9B8AFB",
    "expert_v1": "#F4B942",
    "structured_json_v1": "#F07878",
}
PROMPT_LABELS = {
    "letter_choice_v1": "Zero-shot",
    "few_shot_v1": "Few-shot",
    "expert_v1": "Expert",
    "structured_json_v1": "JSON structuré",
}
PROMPT_EXPLANATIONS = {
    "letter_choice_v1": "Consigne directe : répondre uniquement par la lettre choisie.",
    "few_shot_v1": "La consigne comprend des exemples de réponses attendues.",
    "expert_v1": "La consigne demande une réponse dans un rôle d'expert du sujet.",
    "structured_json_v1": "La réponse doit respecter un schéma JSON strict.",
}
CHART_COLORS = ["#58A6FF", "#9B8AFB", "#45B8AC", "#F4B942", "#F07878", "#78D6E7"]


def inject_theme() -> None:
    """Styles globaux premium, sans dépendance d'interface additionnelle."""
    st.markdown(
        """<style>
        :root {
          --bg:#07111F; --surface:#101D2F; --surface-2:#14243A; --border:#263A52;
          --text:#E9F1FB; --muted:#9EB0C5; --blue:#58A6FF; --violet:#9B8AFB;
          --teal:#45B8AC; --amber:#F4B942;
        }
        html, body, [data-testid="stAppViewContainer"] { background:var(--bg); }
        .stApp { color:var(--text); background:
          radial-gradient(ellipse at 12% -8%, #17395A 0%, transparent 36%),
          radial-gradient(ellipse at 92% 8%, #27204B 0%, transparent 27%), var(--bg); }
        [data-testid="stHeader"] { background:transparent; }
        [data-testid="stMain"] { background:transparent; }
        [data-testid="stMainBlockContainer"] { max-width:1680px; padding:2.1rem 2.4rem 4rem; }
        [data-testid="stSidebar"] { background:linear-gradient(180deg,#0C192A,#091321 80%); border-right:1px solid #20344B; }
        [data-testid="stSidebar"] * { color:#DCE8F6; }
        [data-testid="stSidebar"] [aria-current="page"] { background:#182B42; border-left:3px solid var(--teal); border-radius:8px; }
        [data-testid="stSidebarNav"] { padding-top:.6rem; }
        h1,h2,h3,h4,p,li,label { color:var(--text); }
        h1 { letter-spacing:-.035em; font-weight:750; }
        h2 { letter-spacing:-.02em; font-weight:680; }
        [data-testid="stCaptionContainer"] p { color:var(--muted); }
        [data-testid="stMetric"] { min-height:132px; padding:1.1rem 1.2rem; border-radius:16px;
          background:linear-gradient(145deg,rgba(22,39,61,.96),rgba(15,29,47,.98));
          border:1px solid var(--border); box-shadow:0 12px 32px rgba(0,0,0,.16); }
        [data-testid="stMetricLabel"] { color:#AFC0D4; font-size:.92rem; font-weight:600; }
        [data-testid="stMetricValue"] { color:#F4F8FD; font-size:1.9rem; font-weight:750; }
        [data-testid="stMetricDelta"] { color:var(--teal); }
        [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] { scroll-margin-top:1rem; }
        div[data-testid="stAlert"] { background:#12243A; border:1px solid #2A4563; border-radius:13px; }
        [data-testid="stExpander"] { background:rgba(16,29,47,.72); border:1px solid var(--border); border-radius:13px; }
        [data-testid="stDataFrame"] { border:1px solid var(--border); border-radius:12px; overflow:hidden; }
        [data-baseweb="select"] > div, [data-baseweb="input"] > div, textarea {
          background:#101D2F !important; border-color:#304761 !important; color:var(--text) !important; }
        [data-testid="stDownloadButton"] button, [data-testid="stButton"] button {
          border:1px solid #35516E; background:#142943; color:#EAF4FF; border-radius:10px; }
        [data-testid="stDownloadButton"] button:hover, [data-testid="stButton"] button:hover {
          border-color:var(--teal); color:#fff; }
        hr { border-color:#263A52; }
        .brand-hero { position:relative; overflow:hidden; padding:2.15rem 2.25rem; margin:.1rem 0 1.35rem;
          border:1px solid #35516E; border-radius:22px;
          background:linear-gradient(112deg,rgba(20,48,76,.98),rgba(31,35,70,.96) 65%,rgba(19,47,59,.96));
          box-shadow:0 22px 55px rgba(0,0,0,.23); }
        .brand-hero:after { content:""; position:absolute; width:260px; height:260px; right:-55px; top:-125px;
          border-radius:50%; border:1px solid rgba(116,204,226,.3); box-shadow:0 0 0 32px rgba(116,204,226,.035),0 0 0 68px rgba(116,204,226,.025); }
        .brand-eyebrow { color:#81D8D0; text-transform:uppercase; letter-spacing:.15em; font-size:.72rem; font-weight:750; }
        .brand-title { color:#F4F8FD; font-size:clamp(1.8rem,3.1vw,3rem); line-height:1.1; font-weight:780; margin:.5rem 0; }
        .brand-subtitle { color:#B5C8DD; max-width:850px; font-size:1.02rem; margin:0; }
        .page-kicker { color:#78D6E7; text-transform:uppercase; letter-spacing:.13em; font-size:.72rem; font-weight:750; margin-bottom:.3rem; }
        .section-heading { border-bottom:1px solid #263A52; padding:.45rem 0 .7rem; margin:1.3rem 0 .25rem; }
        .section-heading span { color:var(--muted); font-size:.86rem; font-weight:450; margin-left:.55rem; }
        .insight-card { background:linear-gradient(145deg,#12233A,#101A2A); border:1px solid #2A405A;
          padding:1rem 1.15rem; border-radius:14px; min-height:105px; }
        .insight-label { color:#8FA6C0; font-size:.78rem; text-transform:uppercase; letter-spacing:.08em; }
        .insight-value { color:#F4F8FD; font-size:1.25rem; font-weight:700; padding-top:.32rem; }
        .insight-note { color:#AFC0D4; font-size:.84rem; padding-top:.18rem; }
        @media (max-width: 900px) {
          [data-testid="stMainBlockContainer"] { padding:1.3rem 1rem 3rem; }
          .brand-hero { padding:1.5rem; }
        }
        </style>""",
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str) -> None:
    st.markdown('<div class="page-kicker">Trivial AI · LLM Benchmark Analytics</div>', unsafe_allow_html=True)
    st.title(title)
    st.caption(subtitle)
    st.caption(f"Gold DuckDB · mise à jour : {latest_evaluation_date()}")


def section_header(title: str, detail: str = "") -> None:
    suffix = f"<span>{detail}</span>" if detail else ""
    st.markdown(f'<div class="section-heading"><h3>{title}{suffix}</h3></div>', unsafe_allow_html=True)


def database_guard(required: tuple[str, ...] = ()) -> bool:
    if not DB_PATH.exists():
        st.error(f"Base Gold introuvable : `{DB_PATH}`. Reconstruisez Gold avec la procédure du README.")
        return False
    try:
        tables = available_tables()
    except Exception as exc:
        st.error(f"Connexion DuckDB en lecture seule impossible : {exc}")
        return False
    missing = [name for name in required if name not in tables]
    if missing:
        st.error("Tables Gold requises absentes : " + ", ".join(f"`{x}`" for x in missing))
        return False
    return True


def pct(value: Any, digits: int = 1) -> str:
    if value is None or pd.isna(value):
        return "N/D"
    return f"{float(value):.{digits}%}"


def number(value: Any, digits: int = 0) -> str:
    if value is None or pd.isna(value):
        return "N/D"
    return f"{float(value):,.{digits}f}".replace(",", " ")


def metric_card(label: str, value: Any, help_text: str, denominator: str | None = None) -> None:
    st.metric(label, value, help=help_text)
    if denominator:
        st.caption(denominator)


def empty_state(message: str) -> None:
    st.info(message)


def layout_chart(fig: Any, height: int = 380) -> Any:
    fig.update_layout(
        template="plotly_dark",
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(16,29,47,.60)",
        font={"color": "#DCE8F6", "family": "Inter, Arial"},
        margin={"l": 24, "r": 24, "t": 62, "b": 34},
        legend_title_text="",
        hoverlabel={"bgcolor": "#162A42", "bordercolor": "#45627F", "font": {"color": "#F4F8FD"}},
    )
    fig.update_xaxes(gridcolor="rgba(129,158,190,.13)", zerolinecolor="rgba(129,158,190,.25)")
    fig.update_yaxes(gridcolor="rgba(129,158,190,.13)", zerolinecolor="rgba(129,158,190,.25)")
    return fig


def labeled_bar(frame: pd.DataFrame, x: str, y: str, color: str, title: str, percent: bool = False):
    if frame.empty:
        return None
    fig = px.bar(
        frame,
        x=x,
        y=y,
        color=color,
        barmode="group",
        title=title,
        color_discrete_map=MODEL_COLORS | PROMPT_COLORS,
        hover_data=[column for column in ("evaluated_questions", "correct_answers") if column in frame],
    )
    if percent:
        fig.update_xaxes(tickformat=".0%", range=[0, 1])
    return layout_chart(fig)


def download_csv(label: str, frame: pd.DataFrame, filename: str, key: str) -> None:
    if frame.empty:
        st.caption("Aucune ligne à exporter avec ces filtres.")
        return
    st.download_button(label, frame.to_csv(index=False).encode("utf-8-sig"), filename, "text/csv", key=key)
