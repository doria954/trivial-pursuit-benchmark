"""Point d'entrée Streamlit et navigation explicite sur six pages."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from dashboard.lib.common import inject_theme

st.set_page_config(
    page_title="Trivial AI · LLM Benchmark Analytics",
    page_icon="🦆",
    layout="wide",
    initial_sidebar_state="expanded",
)

pages = {
    "ANALYSE": [
        st.Page("pages/1_Vue_d_ensemble.py", title="Vue d’ensemble", icon="📊", default=True),
        st.Page("pages/2_Comparaison_des_modeles.py", title="Comparaison des modèles", icon="⚖️"),
        st.Page("pages/3_Prompt_Engineering.py", title="Prompt Engineering", icon="✳️"),
    ],
    "DIAGNOSTIC": [
        st.Page("pages/4_Analyse_statistique.py", title="Analyse statistique", icon="🔬"),
        st.Page("pages/5_Performance_technique.py", title="Performance technique", icon="⚙️"),
        st.Page("pages/6_Exploration_et_diagnostic.py", title="Exploration et diagnostic", icon="🔎"),
    ],
}

current_page = st.navigation(pages, position="sidebar")
inject_theme()
st.sidebar.markdown("# 🦆 Trivial AI")
st.sidebar.caption("LLM Benchmark Analytics")
st.sidebar.divider()
st.sidebar.markdown("**Gold DuckDB** · lecture seule")
st.sidebar.caption("Données Gold validées · périmètres séparés")
current_page.run()
