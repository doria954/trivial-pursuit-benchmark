"""Lance la synthèse monopage seule; le parcours détaillé reste dashboard/app.py."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from dashboard.lib.common import inject_theme

st.set_page_config(
    page_title="Trivial AI · Synthèse",
    page_icon="🦆",
    layout="wide",
    initial_sidebar_state="collapsed",
)
inject_theme()
runpy.run_path(str(PROJECT_ROOT / "dashboard" / "pages" / "1_Vue_d_ensemble.py"))
