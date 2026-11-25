"""Analyse les tables Gold et ajoute des résultats au schéma statistics.

Les exécutions sont append-only : un identifiant d'analyse déjà présent
est refusé et les réponses de benchmark restent intactes.
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.contingency_tables import cochrans_q, mcnemar
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "gold" / "benchmark.duckdb"
ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def num(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def metric(scope: str, group: str, name: str, value: Any,
           numerator: Any, denominator: Any, unit: str,
           method: str = "descriptif", low: Any = None, high: Any = None,
           details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"scope": scope, "group_key": group, "metric_name": name,
            "value": num(value), "numerator": num(numerator),
            "denominator": num(denominator), "unit": unit, "method": method,
            "ci_low": num(low), "ci_high": num(high),
            "metadata_json": json_text(details or {})}


def wilson_interval(successes: int, trials: int) -> tuple[float | None, float | None]:
    """IC de Wilson bilatéral pour une proportion non pondérée."""
    if trials <= 0:
        return None, None
    lo, hi = proportion_confint(successes, trials, alpha=0.05, method="wilson")
    return float(lo), float(hi)


def stratified_mean_interval(frame: pd.DataFrame, column: str,
                             bounds: tuple[float, float] | None = None) -> dict[str, Any]:
    """Moyenne de Hájek et IC t avec variance stratifiée et correction finie.

    N_h est reconstruit depuis le poids N_h/n_h et le nombre de lignes du plan.
    Les strates recensées contribuent zéro à la variance. Une strate non recensée
    avec un seul résultat admissible rend l'IC indisponible, car sa variance
    intra-strate n'est pas estimable.
    """
    data = frame.dropna(subset=[column, "sampling_weight", "sample_stratum_id"]).copy()
    if data.empty:
        return {"estimate": None, "low": None, "high": None, "variance": None,
                "reason": "aucune observation admissible", "strata": []}
    strata = []
    pop_total = 0
    weighted_total = 0.0
    for stratum, group in data.groupby("sample_stratum_id", dropna=False):
        weights = pd.to_numeric(group.sampling_weight, errors="coerce")
        if weights.isna().any() or not np.allclose(weights, weights.iloc[0]):
            return {"estimate": None, "low": None, "high": None, "variance": None,
                    "reason": f"poids incohérents dans la strate {stratum}", "strata": strata}
        n_h = len(group)
        N_h = int(round(float(weights.iloc[0]) * n_h))
        if N_h < n_h or N_h <= 0:
            return {"estimate": None, "low": None, "high": None, "variance": None,
                    "reason": f"effectif incohérent dans la strate {stratum}", "strata": strata}
        mean_h = float(pd.to_numeric(group[column]).mean())
        census = N_h == n_h
        s2 = float(pd.to_numeric(group[column]).var(ddof=1)) if n_h > 1 else None
        strata.append({"stratum": str(stratum), "N_h": N_h, "n_h": n_h,
                       "certainty": census, "mean": mean_h, "sample_variance": s2})
        pop_total += N_h
        weighted_total += N_h * mean_h
    estimate = weighted_total / pop_total
    components = []
    for item in strata:
        if item["certainty"]:
            continue
        if item["n_h"] < 2:
            return {"estimate": estimate, "low": None, "high": None, "variance": None,
                    "reason": f"une observation dans la strate non exhaustive {item['stratum']}",
                    "strata": strata}
        term = ((item["N_h"] / pop_total) ** 2
                * (1 - item["n_h"] / item["N_h"])
                * item["sample_variance"] / item["n_h"])
        components.append((term, item["n_h"] - 1))
    variance = sum(term for term, _ in components)
    if not components:
        return {"estimate": estimate, "low": estimate, "high": estimate, "variance": 0.0,
                "reason": None, "strata": strata}
    df_denom = sum(term * term / df for term, df in components if term > 0)
    df = variance * variance / df_denom if df_denom else sum(df for _, df in components)
    half = float(stats.t.ppf(0.975, df)) * math.sqrt(variance) if df > 0 else math.nan
    low, high = estimate - half, estimate + half
    if bounds is not None:
        low, high = max(bounds[0], low), min(bounds[1], high)
    return {"estimate": estimate, "low": low,
            "high": high, "variance": variance,
            "degrees_freedom": df, "reason": None, "strata": strata}


def paired_mean_interval(values: pd.Series) -> tuple[float | None, float | None, float | None]:
    """IC t bilatéral à 95 % de la différence moyenne appariée non pondérée."""
    values = pd.to_numeric(values, errors="coerce").dropna()
    if values.empty:
        return None, None, None
    estimate = float(values.mean())
    if len(values) < 2:
        return estimate, None, None
    standard_error = float(values.std(ddof=1) / math.sqrt(len(values)))
    half = float(stats.t.ppf(0.975, len(values) - 1)) * standard_error
    return estimate, estimate - half, estimate + half


def random_chance(question_type: Any, incorrect_answers: Any) -> float | None:
    """Probabilité théorique d'une réponse juste au hasard pour une question."""
    try:
        incorrect_count = 0 if incorrect_answers is None else len(incorrect_answers)
        choices = 2 if str(question_type).lower() == "boolean" else incorrect_count + 1
    except TypeError:
        return None
    return 1.0 / choices if choices > 0 else None


JSON_FENCE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
JSON_ANSWER_PREFIX = re.compile(r"^\s*\{\s*[\"']answer[\"']\s*:\s*[\"']([A-D])(?:[\"']|\s*$)", re.IGNORECASE)
ANSWER_MARKER = re.compile(r"\b(?:final\s+)?answer\s*(?:is|:|=)\s*", re.IGNORECASE)


def diagnostic_json_candidate(raw: Any, choice_order: Any,
                              finish_reason: Any = None) -> tuple[str | None, str]:
    """Récupère de façon conservatrice une réponse JSON non conforme, pour diagnostic seulement."""
    if not isinstance(raw, str):
        return None, "uninterpretable"
    try:
        choices = json.loads(choice_order) if isinstance(choice_order, str) else choice_order
        allowed = {str(item[0]).upper() for item in choices}
    except (TypeError, ValueError, json.JSONDecodeError, IndexError):
        return None, "uninterpretable"

    def candidate_from(value: Any) -> str | None:
        if not isinstance(value, dict) or not isinstance(value.get("answer"), str):
            return None
        letter = value["answer"].strip().upper()
        return letter if re.fullmatch(r"[A-D]", letter) and letter in allowed else None

    try:
        decoded = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        decoded = None
    letter = candidate_from(decoded)
    if letter:
        return letter, "json_non_strict_schema_or_case"

    fenced_objects = []
    for match in JSON_FENCE.finditer(raw):
        try:
            fenced_objects.append(json.loads(match.group(1)))
        except (json.JSONDecodeError, TypeError):
            continue
    if len(fenced_objects) == 1 and (letter := candidate_from(fenced_objects[0])):
        return letter, "markdown_fenced_json"

    # Accepte un seul objet JSON complet, même s'il est entouré d'un commentaire.
    embedded_objects = []
    for match in re.finditer(r"\{[^{}]*\}", raw):
        try:
            embedded_objects.append(json.loads(match.group(0)))
        except (json.JSONDecodeError, TypeError):
            continue
    if not fenced_objects and len(embedded_objects) == 1 and (letter := candidate_from(embedded_objects[0])):
        return letter, "embedded_json_object"

    markers = list(ANSWER_MARKER.finditer(raw))
    if len(markers) == 1:
        answer_text = raw[markers[0].end():markers[0].end() + 120].strip()
        match = re.match(r"([A-D])(?=\s|[).:]|$)", answer_text, re.IGNORECASE)
        if match and match.group(1).upper() in allowed:
            return match.group(1).upper(), "explicit_answer_letter"
        # Un texte de choix n'est accepté que s'il suit explicitement « answer is ».
        line = answer_text.splitlines()[0].strip().rstrip(".!? ")
        normalized = " ".join(line.split()).casefold()
        matching = [str(item[0]).upper() for item in choices
                    if " ".join(str(item[1]).split()).casefold() == normalized]
        if len(matching) == 1:
            return matching[0], "explicit_answer_text"

    if finish_reason == "length" and (match := JSON_ANSWER_PREFIX.match(raw)):
        letter = match.group(1).upper()
        if letter in allowed:
            return letter, "truncated_json_answer_prefix"
    return None, "truncated_uninterpretable" if finish_reason == "length" else "other_uninterpretable"


def diagnostic_json_scores(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Ajoute des scores secondaires dérivés du brut, sans toucher aux scores Gold."""
    rows = []
    causes: dict[str, int] = {}
    cause_correct: dict[str, int] = {}
    recovered_correct = 0
    recovered_count = 0
    strict_interpretable = 0
    for _, row in frame.iterrows():
        strict = bool(row.get("format_valid")) and bool(row.get("letter_valid"))
        if str(row.get("prompt_id")) != "structured_json_v1":
            strict_interpretable += int(strict)
            rows.append(bool(row.get("ai_correct")))
            continue
        if strict:
            strict_interpretable += 1
            rows.append(bool(row.get("ai_correct")))
            continue
        letter, cause = diagnostic_json_candidate(row.get("raw_response"),
                                                   row.get("choice_order"),
                                                   row.get("finish_reason"))
        causes[cause] = causes.get(cause, 0) + 1
        is_correct = False
        if letter:
            recovered_count += 1
            try:
                choices = json.loads(row["choice_order"])
                answer_by_letter = {str(k).upper(): str(v) for k, v in choices}
                normalize = lambda value: " ".join(str(value).split()).casefold()
                is_correct = normalize(answer_by_letter[letter]) == normalize(row["correct_answer"])
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                is_correct = False
        recovered_correct += int(is_correct)
        cause_correct[cause] = cause_correct.get(cause, 0) + int(is_correct)
        rows.append(is_correct)
    result = frame.copy()
    result["diagnostic_correct"] = pd.array(rows, dtype="boolean")
    details = {"causes": causes, "strict_interpretable": strict_interpretable,
               "cause_correct": cause_correct,
               "recovered_invalid_count": recovered_count,
               "recovered_invalid_correct": recovered_correct,
               "uninterpretable_invalid_count": len(frame) - strict_interpretable - recovered_count}
    return result, details


def load_complete(conn: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    return conn.execute("""
        select r.*, q.question_type, q.incorrect_answers
        from intermediate.int_benchmark_results r
        join staging.stg_questions q using (question_id)
    """).fetchdf()


def load_experiment(conn: duckdb.DuckDBPyConnection, experiment_id: str) -> pd.DataFrame:
    return conn.execute("""
        select * from experimental_intermediate.int_experiment_results
        where experiment_id = ?
    """, [experiment_id]).fetchdf()


def summarize_group(frame: pd.DataFrame, scope: str, label: str,
                    experimental: bool) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    errors = frame.technical_error.notna()
    completed = frame.loc[~errors].copy()
    n, n_done = len(frame), len(completed)
    correct = completed.ai_correct.fillna(False).astype(bool)
    n_correct = int(correct.sum())
    accuracy = float(correct.mean()) if n_done else None
    rows += [
        metric(scope, label, "attempted_responses", n, n, n, "réponse"),
        metric(scope, label, "technical_errors", int(errors.sum()), int(errors.sum()), n, "réponse"),
        metric(scope, label, "completed_responses", n_done, n_done, n, "réponse"),
        metric(scope, label, "correct_answers", n_correct, n_correct, n_done, "réponse"),
        metric(scope, label, "invalid_format", int((~completed.format_valid.fillna(False).astype(bool)).sum()),
               None, n_done, "réponse"),
        metric(scope, label, "accuracy_raw", accuracy, n_correct, n_done, "proportion"),
    ]
    if not experimental and n_done:
        lo, hi = wilson_interval(n_correct, n_done)
        rows.append(metric(scope, label, "accuracy_wilson_95", accuracy, n_correct, n_done,
                           "proportion", "Wilson non pondéré; indicatif sous un modèle de répétition, les 5 299 questions sont recensées",
                           lo, hi))
    if experimental:
        eligible = completed.loc[completed.eligible_for_confirmatory_analysis.fillna(False).astype(bool)].copy()
        e_correct = eligible.ai_correct.fillna(False).astype(bool)
        e_n = len(eligible)
        lo, hi = wilson_interval(int(e_correct.sum()), e_n)
        rows.append(metric(scope, label, "accuracy_raw_confirmatory_subset",
                           float(e_correct.mean()) if e_n else None, int(e_correct.sum()), e_n,
                           "proportion", "Wilson non pondéré exploratoire", lo, hi))
        rows.append(metric(scope, label, "confirmatory_eligible_responses", e_n, e_n, n, "réponse"))
        if e_n:
            weighted = stratified_mean_interval(
                eligible.assign(_outcome=e_correct.astype(float)), "_outcome", bounds=(0.0, 1.0))
            weighted_values = pd.to_numeric(eligible.sampling_weight, errors="coerce")
            weighted_correct = float(np.sum(weighted_values * e_correct.astype(float)))
            weighted_denominator = float(weighted_values.sum())
            rows.append(metric(scope, label, "accuracy_weighted", weighted["estimate"],
                               weighted_correct, weighted_denominator, "proportion",
                               "Estimateur de Hájek; variance stratifiée avec correction de population finie",
                               weighted.get("low"), weighted.get("high"),
                               {"reason": weighted.get("reason"), "variance": weighted.get("variance"),
                                "strata": weighted.get("strata", [])}))
    # Pour les expériences, la baseline est calculée sur le même sous-ensemble
    # confirmatoire que l'accuracy pondérée. Pour le recensement complet, chaque
    # question a un poids unitaire.
    baseline_rows = (completed.loc[completed.eligible_for_confirmatory_analysis.fillna(False).astype(bool)]
                     if experimental else completed)
    numerator = denominator = 0.0
    for _, row in baseline_rows.iterrows():
        chance = random_chance(row.get("question_type"), row.get("incorrect_answers"))
        weight = num(row.get("sampling_weight")) if experimental else 1.0
        if chance is not None and weight is not None:
            numerator += weight * chance
            denominator += weight
    baseline = numerator / denominator if denominator else None
    rows.append(metric(scope, label,
                       "random_baseline_weighted" if experimental else "random_baseline",
                       baseline, numerator, denominator, "proportion",
                       "Moyenne pondérée des probabilités 1/k selon les choix Silver" if experimental
                       else "Moyenne des probabilités théoriques 1/k sur les questions évaluées"))
    if len(baseline_rows) and experimental:
        baseline_weights = pd.to_numeric(baseline_rows.sampling_weight, errors="coerce")
        comparison_accuracy = float(np.average(
            baseline_rows.ai_correct.fillna(False).astype(float), weights=baseline_weights))
    else:
        comparison_accuracy = (float(baseline_rows.ai_correct.fillna(False).astype(bool).mean())
                               if len(baseline_rows) else None)
    if comparison_accuracy is not None and baseline is not None:
        rows.append(metric(scope, label, "accuracy_minus_random_baseline",
                           comparison_accuracy - baseline, None, denominator,
                           "proportion", "Différence descriptive d'accuracy face à la baseline aléatoire"))
    valid = completed.format_valid.fillna(False).astype(bool)
    rows.append(metric(scope, label, "format_compliance", float(valid.mean()) if n_done else None,
                       int(valid.sum()), n_done, "proportion"))
    times = pd.to_numeric(completed.response_time_seconds, errors="coerce").dropna()
    if len(times):
        rows.extend([
            metric(scope, label, "latency_mean_seconds", times.mean(), None, len(times), "seconde"),
            metric(scope, label, "latency_sd_seconds", times.std(ddof=1) if len(times) > 1 else 0.0,
                   None, len(times), "seconde"),
            *[metric(scope, label, f"latency_p{p}_seconds", times.quantile(p / 100), None,
                     len(times), "seconde") for p in (50, 95, 99)],
        ])
    for col in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "total_tokens"):
        if col in frame:
            tokens = pd.to_numeric(frame[col], errors="coerce").dropna()
            rows.append(metric(scope, label, f"{col}_sum", tokens.sum() if len(tokens) else None,
                               len(tokens), len(frame), "token", "somme des métadonnées effectivement disponibles"))
            rows.append(metric(scope, label, f"{col}_mean", tokens.mean() if len(tokens) else None,
                               None, len(tokens), "token", "moyenne des métadonnées effectivement disponibles"))
    if experimental and len(frame) and frame.prompt_id.astype(str).eq("structured_json_v1").all():
        diagnostic, details = diagnostic_json_scores(completed)
        recovered = int(details["recovered_invalid_count"])
        recovered_correct = int(details["recovered_invalid_correct"])
        interpretable = int(details["strict_interpretable"]) + recovered
        diagnostic_correct = int(diagnostic.diagnostic_correct.fillna(False).astype(bool).sum())
        raw_parse_failures = 0
        for raw in completed.raw_response:
            try:
                json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                raw_parse_failures += 1
        rows.extend([
            metric(scope, label, "json_strict_valid_responses", details["strict_interpretable"],
                   details["strict_interpretable"], n_done, "réponse",
                   "Format JSON strict original; score historique inchangé"),
            metric(scope, label, "json_raw_parse_failures", raw_parse_failures,
                   raw_parse_failures, n_done, "réponse", "json.loads sur le texte brut, sans récupération"),
            metric(scope, label, "json_diagnostic_recovered_invalid_responses", recovered,
                   recovered, n_done, "réponse", "Diagnostic seulement; réponses hors protocole strict"),
            metric(scope, label, "json_diagnostic_recovered_correct_responses", recovered_correct,
                   recovered_correct, recovered, "réponse", "Diagnostic seulement; scores historiques inchangés"),
            metric(scope, label, "json_diagnostic_uninterpretable_invalid_responses",
                   details["uninterpretable_invalid_count"], details["uninterpretable_invalid_count"],
                   n_done, "réponse", "Réponses hors format sans lettre récupérable par les règles explicites"),
            metric(scope, label, "json_diagnostic_interpretable_responses", interpretable,
                   interpretable, n_done, "réponse", "Format strict ou récupération diagnostique"),
            metric(scope, label, "json_diagnostic_accuracy_interpretable",
                   diagnostic_correct / interpretable if interpretable else None,
                   diagnostic_correct, interpretable, "proportion",
                   "Diagnostic conditionnel aux réponses interprétables; biais de sélection possible"),
            metric(scope, label, "json_diagnostic_accuracy_all_500",
                   diagnostic_correct / n_done if n_done else None,
                   diagnostic_correct, n_done, "proportion",
                   "Diagnostic secondaire; les réponses non interprétables restent incorrectes"),
        ])
        weights = pd.to_numeric(diagnostic.sampling_weight, errors="coerce")
        scores = diagnostic.diagnostic_correct.fillna(False).astype(float)
        weighted = stratified_mean_interval(
            diagnostic.assign(_diagnostic_outcome=scores), "_diagnostic_outcome", bounds=(0.0, 1.0))
        strict_weighted_accuracy = float(np.average(
            completed.ai_correct.fillna(False).astype(float), weights=weights)) if len(completed) else None
        diagnostic_weighted_accuracy = weighted.get("estimate")
        rows.append(metric(scope, label, "json_diagnostic_accuracy_weighted",
                           diagnostic_weighted_accuracy, float((weights * scores).sum()),
                           float(weights.sum()), "proportion",
                           "Diagnostic secondaire pondéré par strate; les réponses non interprétables sont incorrectes",
                           weighted.get("low"), weighted.get("high"),
                           {"reason": weighted.get("reason"), "variance": weighted.get("variance"),
                            "strata": weighted.get("strata", [])}))
        rows.append(metric(scope, label, "json_diagnostic_accuracy_gain_raw",
                           diagnostic_correct / n_done - n_correct / n_done if n_done else None,
                           recovered_correct, n_done, "proportion",
                           "Hausse diagnostique sur le score strict; sans modification du score historique"))
        rows.append(metric(scope, label, "json_diagnostic_accuracy_gain_weighted",
                           diagnostic_weighted_accuracy - strict_weighted_accuracy
                           if diagnostic_weighted_accuracy is not None and strict_weighted_accuracy is not None
                           else None,
                           float((weights * scores).sum()
                                 - (weights * completed.ai_correct.fillna(False).astype(float)).sum()),
                           float(weights.sum()), "proportion",
                           "Écart pondéré diagnostique moins strict; analyse secondaire uniquement"))
        for cause, count in sorted(details["causes"].items()):
            rows.append(metric(scope, label, f"json_diagnostic_cause_{cause}", count,
                               count, n_done, "réponse", "Catégorie de récupération diagnostique"))
            rows.append(metric(scope, label, f"json_diagnostic_cause_{cause}_correct",
                               details["cause_correct"].get(cause, 0),
                               details["cause_correct"].get(cause, 0), count, "réponse",
                               "Réponses correctes récupérées dans cette catégorie; score strict inchangé"))
        length_count = int(completed.finish_reason.astype(str).eq("length").sum())
        rows.append(metric(scope, label, "json_finish_reason_length", length_count,
                           length_count, n_done, "réponse", "Métadonnée de génération distante"))
        limit_counts = []
        for _, item in completed.iterrows():
            try:
                limit = json.loads(item.generation_parameters).get("max_tokens")
                limit_counts.append(num(item.completion_tokens) is not None
                                    and limit is not None
                                    and int(item.completion_tokens) >= int(limit))
            except (TypeError, ValueError, json.JSONDecodeError):
                limit_counts.append(False)
        at_limit = int(sum(limit_counts))
        rows.append(metric(scope, label, "json_completion_at_generation_limit", at_limit,
                           at_limit, n_done, "réponse", "completion_tokens >= max_tokens configuré"))
        rows.append(metric(scope, label, "json_reasoning_metadata_zero_responses",
                           int(completed.thinking_status.eq("zero_reasoning_tokens_reported").sum()),
                           None, n_done, "réponse", "Métadonnée thinking rapportée par le proxy"))
    return rows


def test_row(scope: str, name: str, group: str, n: int, statistic: Any, p_value: Any,
             effect_name: str, effect: Any, low: Any = None, high: Any = None,
             details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"scope": scope, "test_name": name, "group_key": group, "n_pairs": n,
            "statistic": num(statistic), "p_value": num(p_value), "p_holm": None,
            "effect_name": effect_name, "effect_value": num(effect),
            "effect_ci_low": num(low), "effect_ci_high": num(high),
            "details_json": json_text(details or {})}


def paired_tests(frame: pd.DataFrame, scope: str, experimental: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    eligible = frame.loc[frame.technical_error.isna() & frame.ai_correct.notna()].copy()
    if experimental:
        eligible = eligible.loc[eligible.eligible_for_confirmatory_analysis.fillna(False).astype(bool)]
        # Le Q de Cochran standard est non pondéré; sa p-value reste exploratoire.
        for model, model_rows in eligible.groupby("model_name", dropna=False):
            prompts = sorted(model_rows.prompt_id.dropna().unique())
            ids_per_question = model_rows.groupby("question_id").prompt_id.nunique()
            common = ids_per_question[ids_per_question == len(prompts)].index
            matrix = model_rows[model_rows.question_id.isin(common)].pivot(
                index="question_id", columns="prompt_id", values="ai_correct").dropna()
            if len(prompts) >= 3 and len(matrix):
                q = cochrans_q(matrix[prompts].astype(int).to_numpy())
                rates = model_rows.groupby("prompt_id").apply(
                    lambda g: np.average(g.ai_correct.astype(float), weights=g.sampling_weight),
                    include_groups=False)
                out.append(test_row(scope, "cochran_q_unweighted_exploratory", f"model={model}",
                                    len(matrix), q.statistic, q.pvalue,
                                    "écart des accuracies pondérées", rates.max() - rates.min(),
                                    details={"prompts": prompts, "complete_common_questions": len(matrix),
                                             "excluded_questions": int(model_rows.question_id.nunique()-len(matrix)),
                                             "limite": "test Q non pondéré sur allocation disproportionnée"}))
            pair_rows = []
            for a, b in itertools.combinations(prompts, 2):
                pair = model_rows[model_rows.prompt_id.isin([a, b])].pivot(
                    index="question_id", columns="prompt_id", values="ai_correct").dropna()
                if pair.empty:
                    continue
                # Convention : différence a-b; discordants a seul correct / b seul correct.
                a_only = int((pair[a].astype(bool) & ~pair[b].astype(bool)).sum())
                b_only = int((~pair[a].astype(bool) & pair[b].astype(bool)).sum())
                table = np.array([[int((~pair[a].astype(bool) & ~pair[b].astype(bool)).sum()), b_only],
                                  [a_only, int((pair[a].astype(bool) & pair[b].astype(bool)).sum())]])
                test = mcnemar(table, exact=True, correction=False)
                discordant = a_only + b_only
                ci = proportion_confint(a_only, discordant, method="beta") if discordant else (0.0, 1.0)
                odds = a_only / b_only if b_only else (math.inf if a_only else 1.0)
                low_or = ci[0] / (1 - ci[0]) if ci[0] < 1 else math.inf
                high_or = ci[1] / (1 - ci[1]) if ci[1] < 1 else math.inf
                delta = pair[a].astype(float) - pair[b].astype(float)
                delta_frame = pd.DataFrame({"question_id": pair.index, "_delta": delta.to_numpy()}).merge(
                    model_rows[["question_id", "sampling_weight", "sample_stratum_id"]]
                    .drop_duplicates("question_id"), on="question_id", how="left")
                weighted = stratified_mean_interval(delta_frame, "_delta")
                if weighted.get("estimate") is None:
                    effect, effect_low, effect_high = paired_mean_interval(delta)
                    effect_name = "paired_accuracy_difference_a_minus_b_unweighted"
                else:
                    effect, effect_low, effect_high = (weighted.get("estimate"),
                                                       weighted.get("low"), weighted.get("high"))
                    effect_name = "paired_accuracy_difference_a_minus_b_stratified"
                pair_rows.append(test_row(scope, "mcnemar_exact_unweighted_exploratory",
                    f"model={model}; {a} vs {b}", len(pair), test.statistic, test.pvalue,
                    effect_name, effect, effect_low, effect_high,
                    {"a_only_correct": a_only, "b_only_correct": b_only,
                     "unweighted_discordant_odds_ratio_a_only_over_b_only": odds,
                     "discordant_odds_ratio_ci_low": low_or,
                     "discordant_odds_ratio_ci_high": high_or,
                     "weighted_difference_a_minus_b": weighted.get("estimate"),
                     "weighted_difference_ci_low": weighted.get("low"),
                     "weighted_difference_ci_high": weighted.get("high"),
                     "weighted_ci_unavailable_reason": weighted.get("reason")}))
            if pair_rows:
                _, pvals, _, _ = multipletests([r["p_value"] for r in pair_rows], method="holm")
                for row, p_adj in zip(pair_rows, pvals):
                    row["p_holm"] = float(p_adj)
                out.extend(pair_rows)
            if "structured_json_v1" in prompts:
                diagnostic_rows, _ = diagnostic_json_scores(model_rows)
                diagnostic_rows = diagnostic_rows.rename(columns={"diagnostic_correct": "ai_correct_diagnostic"})
                out.extend(diagnostic_prompt_tests(diagnostic_rows, scope, str(model)))
    else:
        # Les analyses du benchmark complet sont des comparaisons appariées exploratoires.
        if "reasoning_tokens" in eligible:
            is_gemma4 = eligible.model_name.astype(str).str.contains("gemma-4", case=False)
            eligible = eligible.loc[~is_gemma4 |
                                    (pd.to_numeric(eligible.reasoning_tokens, errors="coerce") == 0)]
        for prompt, prompt_rows in eligible.groupby("prompt_id", dropna=False):
            models = sorted(prompt_rows.model_name.dropna().unique())
            for a, b in itertools.combinations(models, 2):
                pair = prompt_rows[prompt_rows.model_name.isin([a, b])].pivot(
                    index="question_id", columns="model_name", values="ai_correct").dropna()
                if pair.empty:
                    continue
                a_only = int((pair[a].astype(bool) & ~pair[b].astype(bool)).sum())
                b_only = int((~pair[a].astype(bool) & pair[b].astype(bool)).sum())
                table = np.array([[int((~pair[a].astype(bool) & ~pair[b].astype(bool)).sum()), b_only],
                                  [a_only, int((pair[a].astype(bool) & pair[b].astype(bool)).sum())]])
                test = mcnemar(table, exact=True, correction=False)
                discordant = a_only + b_only
                ci = proportion_confint(a_only, discordant, method="beta") if discordant else (0.0, 1.0)
                odds = a_only / b_only if b_only else (math.inf if a_only else 1.0)
                delta = pair[a].astype(float) - pair[b].astype(float)
                delta_estimate, delta_low, delta_high = paired_mean_interval(delta)
                out.append(test_row(scope, "mcnemar_exact_unweighted_exploratory",
                    f"{a} vs {b}; prompt={prompt}", len(pair), test.statistic, test.pvalue,
                    "paired_accuracy_difference_a_minus_b", delta_estimate, delta_low, delta_high,
                    {"a_only_correct": a_only, "b_only_correct": b_only,
                     "discordant_odds_ratio_a_only_over_b_only": odds,
                     "discordant_odds_ratio_ci_low": ci[0]/(1-ci[0]) if ci[0] < 1 else math.inf,
                     "discordant_odds_ratio_ci_high": ci[1]/(1-ci[1]) if ci[1] < 1 else math.inf}))
        if out:
            _, pvals, _, _ = multipletests([r["p_value"] for r in out], method="holm")
            for row, p_adj in zip(out, pvals):
                row["p_holm"] = float(p_adj)
    return out


def diagnostic_prompt_tests(model_rows: pd.DataFrame, scope: str,
                            model: str) -> list[dict[str, Any]]:
    """Tests appariés secondaires où seul le résultat JSON est récupéré du brut."""
    out: list[dict[str, Any]] = []
    prompts = sorted(model_rows.prompt_id.dropna().unique())
    ids_per_question = model_rows.groupby("question_id").prompt_id.nunique()
    common = ids_per_question[ids_per_question == len(prompts)].index
    matrix = model_rows[model_rows.question_id.isin(common)].pivot(
        index="question_id", columns="prompt_id", values="ai_correct_diagnostic").dropna()
    if len(prompts) >= 3 and len(matrix):
        q = cochrans_q(matrix[prompts].astype(int).to_numpy())
        rates = model_rows.groupby("prompt_id").apply(
            lambda group: np.average(group.ai_correct_diagnostic.astype(float),
                                     weights=group.sampling_weight),
            include_groups=False)
        out.append(test_row(scope, "cochran_q_json_diagnostic_unweighted_exploratory",
                            f"model={model}", len(matrix), q.statistic, q.pvalue,
                            "étendue des accuracies pondérées diagnostiques",
                            rates.max() - rates.min(),
                            details={"prompts": prompts,
                                     "complete_common_questions": len(matrix),
                                     "limite": "résultat JSON récupéré hors protocole; Q non pondéré"}))

    pair_rows = []
    json_prompt = "structured_json_v1"
    for prompt in (value for value in prompts if value != json_prompt):
        a, b = prompt, json_prompt
        pair = model_rows[model_rows.prompt_id.isin([a, b])].pivot(
            index="question_id", columns="prompt_id", values="ai_correct_diagnostic").dropna()
        if pair.empty:
            continue
        a_ok, b_ok = pair[a].astype(bool), pair[b].astype(bool)
        a_only = int((a_ok & ~b_ok).sum())
        b_only = int((~a_ok & b_ok).sum())
        both_wrong = int((~a_ok & ~b_ok).sum())
        both_right = int((a_ok & b_ok).sum())
        table = np.array([[both_wrong, b_only], [a_only, both_right]])
        test = mcnemar(table, exact=True, correction=False)
        discordant = a_only + b_only
        ci = proportion_confint(a_only, discordant, method="beta") if discordant else (0.0, 1.0)
        odds = a_only / b_only if b_only else (math.inf if a_only else 1.0)
        low_or = ci[0] / (1 - ci[0]) if ci[0] < 1 else math.inf
        high_or = ci[1] / (1 - ci[1]) if ci[1] < 1 else math.inf
        delta = a_ok.astype(float) - b_ok.astype(float)
        delta_frame = pd.DataFrame({"question_id": pair.index, "_delta": delta.to_numpy()}).merge(
            model_rows[["question_id", "sampling_weight", "sample_stratum_id"]]
            .drop_duplicates("question_id"), on="question_id", how="left")
        weighted = stratified_mean_interval(delta_frame, "_delta")
        pair_rows.append(test_row(
            scope, "mcnemar_json_diagnostic_unweighted_exploratory",
            f"model={model}; {a} vs {b}", len(pair), test.statistic, test.pvalue,
            "paired_accuracy_difference_a_minus_b_stratified",
            weighted.get("estimate"), weighted.get("low"), weighted.get("high"),
            {"a_only_correct": a_only, "b_only_correct": b_only,
             "unweighted_discordant_odds_ratio_a_only_over_b_only": odds,
             "discordant_odds_ratio_ci_low": low_or,
             "discordant_odds_ratio_ci_high": high_or,
             "weighted_difference_a_minus_b": weighted.get("estimate"),
             "weighted_difference_ci_low": weighted.get("low"),
             "weighted_difference_ci_high": weighted.get("high"),
             "limite": "score JSON récupéré pour diagnostic; score strict préservé"}))
    if pair_rows:
        _, pvals, _, _ = multipletests([row["p_value"] for row in pair_rows], method="holm")
        for row, adjusted in zip(pair_rows, pvals):
            row["p_holm"] = float(adjusted)
        out.extend(pair_rows)
    return out


def exclusions(frame: pd.DataFrame, experimental: bool) -> list[dict[str, Any]]:
    result = []
    def add(reason: str, count: int, denominator: int) -> None:
        result.append({"reason": reason, "excluded_count": count, "denominator": denominator})
    errors = frame.technical_error.notna()
    done = frame.loc[~errors]
    add("erreur technique: exclue d'accuracy", int(errors.sum()), len(frame))
    add("format invalide: compté incorrect, conservé au dénominateur",
        int((~done.format_valid.fillna(False).astype(bool)).sum()), len(done))
    if experimental:
        state = frame.thinking_status.fillna("reasoning_metadata_unavailable").astype(str)
        add("métadonnées thinking absentes", int((state == "reasoning_metadata_unavailable").sum()), len(frame))
        add("métadonnées thinking non conformes (raisonnement non nul)",
            int((state == "nonzero_reasoning_tokens_reported").sum()), len(frame))
        add("non admissible à l'analyse confirmatoire",
            int((~frame.eligible_for_confirmatory_analysis.fillna(False).astype(bool)).sum()), len(frame))
    elif "reasoning_tokens" in frame:
        g4 = frame.model_name.astype(str).str.contains("gemma-4", case=False)
        tokens = pd.to_numeric(frame.reasoning_tokens, errors="coerce")
        add("Gemma-4: métadonnée reasoning absente", int((g4 & tokens.isna()).sum()), len(frame))
        add("Gemma-4: reasoning_tokens non nul", int((g4 & tokens.fillna(0).ne(0)).sum()), len(frame))
    return result


def analyze(frame: pd.DataFrame, scope: str, experimental: bool,
            allow_partial: bool) -> dict[str, Any]:
    if frame.empty:
        raise ValueError(f"Aucune donnée Gold pour {scope}.")
    group_keys = ["model_name", "prompt_id"] + (["experiment_id"] if experimental else [])
    descriptive: list[dict[str, Any]] = []
    incomplete = []
    question_sets: dict[str, set[str]] = {}
    for key, group in frame.groupby(group_keys, dropna=False):
        values = key if isinstance(key, tuple) else (key,)
        label = " | ".join(f"{name}={value}" for name, value in zip(group_keys, values))
        observed = int(group.question_id.nunique())
        question_sets[label] = set(group.question_id.astype(str))
        expected = 500 if experimental else int(group.dataset_questions.max())
        complete = (observed == expected and group.technical_error.isna().all())
        if experimental:
            complete = complete and group.eligible_for_confirmatory_analysis.fillna(False).all()
        if not complete:
            incomplete.append({"group": label, "observed_questions": observed,
                               "expected_questions": expected,
                               "technical_errors": int(group.technical_error.notna().sum())})
        descriptive.extend(summarize_group(group, scope, label, experimental))
    cohort_keys = ["model_name", "experiment_id"] if experimental else ["prompt_id"]
    if experimental and frame.sample_question_ids_sha256.nunique(dropna=False) != 1:
        incomplete.append({"group": "sample_question_ids_sha256",
                           "reason": "empreintes d'échantillon incohérentes"})
    for key, group in frame.groupby(cohort_keys, dropna=False):
        labels = []
        for label, question_ids in question_sets.items():
            if all(str(value) in label for value in (key if isinstance(key, tuple) else (key,))):
                labels.append((label, question_ids))
        if len(labels) > 1 and any(ids != labels[0][1] for _, ids in labels[1:]):
            incomplete.append({"group": str(key),
                               "reason": "les stratégies ne couvrent pas les mêmes identifiants"})
    if incomplete and not allow_partial:
        raise ValueError("Périmètre incomplet; aucune analyse enregistrée. Terminez les benchmarks, "
                         "ou utilisez --allow-partial pour les descriptifs provisoires. "
                         + json_text(incomplete))
    return {"descriptive": descriptive,
            "tests": paired_tests(frame, scope, experimental) if not incomplete else [],
            "exclusions": exclusions(frame, experimental), "provisional": bool(incomplete),
            "metadata": {"provisional_groups": incomplete, "row_count": len(frame),
                         "unique_questions": int(frame.question_id.nunique()),
                         "inference_status": "withheld_incomplete" if incomplete else "available"}}


def persist(db_path: Path, analysis_id: str, scope: str, experiment_id: str | None,
            output: dict[str, Any]) -> None:
    conn = duckdb.connect(str(db_path))
    try:
        conn.execute("create schema if not exists statistics")
        conn.execute("""create table if not exists statistics.analysis_runs (
            analysis_id varchar primary key, scope varchar not null, experiment_id varchar,
            created_at timestamptz not null, provisional boolean not null, scope_metadata_json varchar not null)""")
        conn.execute("""create table if not exists statistics.descriptive_metrics (
            analysis_id varchar not null, scope varchar, group_key varchar, metric_name varchar,
            value double, numerator double, denominator double, unit varchar, method varchar,
            ci_low double, ci_high double, metadata_json varchar)""")
        conn.execute("""create table if not exists statistics.inferential_tests (
            analysis_id varchar not null, scope varchar, test_name varchar, group_key varchar,
            n_pairs bigint, statistic double, p_value double, p_holm double, effect_name varchar,
            effect_value double, effect_ci_low double, effect_ci_high double, details_json varchar)""")
        conn.execute("""create table if not exists statistics.exclusion_counts (
            analysis_id varchar not null, scope varchar, reason varchar, excluded_count bigint, denominator bigint)""")
        if conn.execute("select count(*) from statistics.analysis_runs where analysis_id=?",
                        [analysis_id]).fetchone()[0]:
            raise ValueError(f"L'identifiant {analysis_id} existe déjà; résultats préservés.")
        with conn:
            conn.execute("insert into statistics.analysis_runs values (?, ?, ?, ?, ?, ?)",
                         [analysis_id, scope, experiment_id, datetime.now(timezone.utc),
                          output["provisional"], json_text(output["metadata"])])
            for key, table in (("descriptive", "descriptive_metrics"),
                               ("tests", "inferential_tests"), ("exclusions", "exclusion_counts")):
                rows = output[key]
                if not rows:
                    continue
                data = pd.DataFrame(rows)
                data.insert(0, "analysis_id", analysis_id)
                if key == "exclusions":
                    data.insert(1, "scope", scope)
                name = f"_rows_{key}"
                conn.register(name, data)
                conn.execute(f"insert into statistics.{table} select * from {name}")
                conn.unregister(name)
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis-id", required=True)
    parser.add_argument("--scope", choices=("complete", "experiment"), required=True)
    parser.add_argument("--experiment-id")
    parser.add_argument("--database", type=Path, default=DEFAULT_DB)
    parser.add_argument("--allow-partial", action="store_true",
                        help="Enregistre uniquement des descriptifs provisoires; les tests sont omis.")
    args = parser.parse_args()
    if not ID_PATTERN.fullmatch(args.analysis_id):
        parser.error("--analysis-id contient des caractères interdits.")
    if args.scope == "experiment" and (not args.experiment_id or not ID_PATTERN.fullmatch(args.experiment_id)):
        parser.error("--scope experiment requiert un --experiment-id valide.")
    if args.scope == "complete" and args.experiment_id:
        parser.error("--experiment-id s'utilise avec --scope experiment.")
    if not args.database.is_file():
        raise FileNotFoundError(f"Base Gold absente: {args.database}")
    # Lecture d'abord en read-only; le contrôle peut donc échouer sans toucher à Gold.
    reader = duckdb.connect(str(args.database), read_only=True)
    try:
        frame = (load_complete(reader) if args.scope == "complete"
                 else load_experiment(reader, args.experiment_id))
    finally:
        reader.close()
    output = analyze(frame, args.scope, args.scope == "experiment", args.allow_partial)
    persist(args.database, args.analysis_id, args.scope, args.experiment_id, output)
    print(f"Analyse {args.analysis_id} enregistrée "
          f"({'PROVISOIRE' if output['provisional'] else 'complète'}).")
    print(f"{len(output['descriptive'])} mesures descriptives; {len(output['tests'])} tests.")
    print("Tables : statistics.analysis_runs, descriptive_metrics, inferential_tests, exclusion_counts.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Erreur d'analyse : {error}", file=sys.stderr)
        raise SystemExit(2)
