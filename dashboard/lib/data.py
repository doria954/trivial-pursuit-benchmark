"""Accès DuckDB en lecture seule avec cache court des résultats."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import duckdb
import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = PROJECT_ROOT / "data" / "gold" / "benchmark.duckdb"


def database_signature() -> tuple[str, int]:
    """Retourne le chemin et la date de modification pour invalider le cache."""
    try:
        modified = DB_PATH.stat().st_mtime_ns
    except OSError:
        modified = 0
    return str(DB_PATH), modified


@st.cache_data(ttl=90, max_entries=64, show_spinner=False)
def _query_cached(
    sql: str,
    params: tuple[Any, ...],
    database_path: str,
    modified_ns: int,
) -> pd.DataFrame:
    del modified_ns  # Inclus dans la clé du cache; DuckDB ne l'utilise pas.
    connection = duckdb.connect(database_path, read_only=True)
    try:
        return connection.execute(sql, list(params)).fetchdf()
    finally:
        connection.close()


def query(sql: str, params: Sequence[Any] = ()) -> pd.DataFrame:
    """Exécute une requête analytique en lecture seule."""
    path, modified = database_signature()
    return _query_cached(sql, tuple(params), path, modified)


def table_exists(schema: str, table: str) -> bool:
    frame = query(
        """select count(*) as n
           from information_schema.tables
           where table_schema = ? and table_name = ?""",
        (schema, table),
    )
    return not frame.empty and int(frame.iloc[0]["n"]) > 0


def available_tables() -> set[str]:
    frame = query(
        "select table_schema || '.' || table_name as table_name "
        "from information_schema.tables"
    )
    return set(frame["table_name"].astype(str)) if not frame.empty else set()


def latest_evaluation_date() -> str:
    try:
        result = query(
            """select max(evaluated_at) as latest
               from intermediate.int_benchmark_results"""
        )
        if result.empty or pd.isna(result.iloc[0]["latest"]):
            return "Date indisponible"
        return pd.Timestamp(result.iloc[0]["latest"]).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return "Date indisponible"
