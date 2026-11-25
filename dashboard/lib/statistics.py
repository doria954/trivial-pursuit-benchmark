"""Sélection explicite des runs statistiques de référence."""

from __future__ import annotations

import json

import pandas as pd

from dashboard.lib.data import query

COMPLETE_RUN = "final-complete-v2-20261125"
PROMPT_RUN = "prompt-study-500-final-20261125"
JSON_RUN = "prompt-study-json-diagnostic-v2-20261125"
REFERENCE_RUNS = (COMPLETE_RUN, PROMPT_RUN, JSON_RUN)


def reference_run_status() -> pd.DataFrame:
    marks = ", ".join("?" for _ in REFERENCE_RUNS)
    return query(
        f"""select analysis_id, scope, experiment_id, created_at, provisional
            from statistics.analysis_runs
            where analysis_id in ({marks})
            order by created_at""",
        REFERENCE_RUNS,
    )


def metrics_for_run(analysis_id: str) -> pd.DataFrame:
    return query(
        """select group_key, metric_name, value, numerator, denominator, unit,
                  ci_low, ci_high, method, metadata_json
           from statistics.descriptive_metrics
           where analysis_id = ?""",
        (analysis_id,),
    )


def tests_for_run(analysis_id: str) -> pd.DataFrame:
    frame = query(
        """select test_name, group_key, n_pairs, statistic, p_value, p_holm,
                  effect_name, effect_value, effect_ci_low, effect_ci_high, details_json
           from statistics.inferential_tests
           where analysis_id = ?""",
        (analysis_id,),
    )
    if "details_json" in frame:
        frame["details"] = frame["details_json"].apply(_parse_json)
    return frame


def exclusions_for_run(analysis_id: str) -> pd.DataFrame:
    return query(
        """select scope, reason, excluded_count, denominator
           from statistics.exclusion_counts where analysis_id = ?""",
        (analysis_id,),
    )


def _parse_json(value: object) -> object:
    if not value:
        return {}
    try:
        return json.loads(str(value))
    except (json.JSONDecodeError, TypeError):
        return str(value)


def metric_value(frame: pd.DataFrame, name: str, group_contains: str | None = None):
    subset = frame.loc[frame["metric_name"].eq(name)]
    if group_contains:
        subset = subset.loc[subset["group_key"].astype(str).str.contains(group_contains, regex=False)]
    if subset.empty:
        return None
    return subset.iloc[0]
