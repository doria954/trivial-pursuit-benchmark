# Trivial Pursuit AI Benchmark

A data-engineering and model-evaluation project comparing language-model answers on 5,299 questions from the [Open Trivia Database (OpenTDB)](https://opentdb.com/).

## Problem and goals

The project measures how well language models answer multiple-choice and true/false trivia questions, how prompt strategies affect results, and how performance varies by category, difficulty, and answer position. It makes the evaluation pipeline and its limitations explicit rather than treating a single accuracy score as a universal model ranking.

## Architecture and technologies

```text
OpenTDB → Bronze CSV → cleaned question set → Parquet analytical table
       → DuckDB + dbt models/tests → statistical analysis → Streamlit dashboard
```

- Python and pandas for collection, cleaning, experiment design, and evaluation.
- Parquet and DuckDB for local analytical storage.
- dbt for staging, intermediate, and mart models with data tests.
- SciPy/Statsmodels for statistical comparisons.
- Streamlit and Plotly for interactive exploration.
- Ollama for local inference; an optional compatible remote provider can be configured locally.

## Repository layout

- `src/` — collection, transformation, model runners, prompt experiments, and statistical analysis.
- `dbt_project/` — staging, intermediate, and mart models and tests.
- `dashboard/` — multi-page and single-page Streamlit dashboards.
- `documentation/` — architecture, decisions, and current project notes.
- `data/bronze/questions_raw.csv` — OpenTDB questions, distributed with attribution under CC BY-SA 4.0.

Answer outputs, Parquet tables, DuckDB databases, caches, tokens, and model files are local artifacts and are not part of this release.

## Setup

Python 3.13 is the project’s tested target. Install the declared dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Rebuild Silver and Gold from locally available benchmark answers:

```bash
python src/build_silver_obt.py
dbt build --project-dir dbt_project --profiles-dir dbt_project --vars '{"enable_experimental_models": true}'
```

Start a dashboard with:

```bash
streamlit run dashboard/app.py
```

New benchmark inferences require a locally configured Ollama model or a separately configured provider and may consume substantial time or quota. The repository does not include model credentials or generated answer files.

## Recorded benchmark results

The project’s documented local run evaluated two primary models on the same 5,299 questions:

| Model and runtime | Correct | Accuracy | Mean latency | Technical errors |
| --- | ---: | ---: | ---: | ---: |
| Gemma 3 1B, local Ollama | 2,207 / 5,299 | 41.65% | 3.50 s | 0 |
| Gemma 4 12B, remote inference | 3,771 / 5,299 | 71.16% | 1.54 s | 0 |

For the remote model, 19 invalid-format answers were counted as incorrect. The figures describe the recorded run and depend on the exact model/runtime and prompt configuration. Generated response rows are not redistributed, so reproducing these figures requires rerunning inference under an authorized configuration.

The project documentation records a dbt validation with 17 models and 79 tests passing. The experimental dataset contains 2,000 evaluations across four prompt strategies; those experiments are exploratory and are not interchangeable with the two primary benchmark runs.

## Data rights and privacy

OpenTDB’s question dataset is attributed to OpenTDB and distributed under [Creative Commons Attribution-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-sa/4.0/). Keep the attribution and share-alike notice if redistributing the question file. No model response dataset or inference archive is included because its redistribution terms are not confirmed.

The project code has no declared license. No API/session tokens, provider keys, local backups, absolute home-directory paths, or personal documents should be published. The existing Git history must be sanitized before this repository can be made public because historical documentation contains local backup paths.

## Limitations

- The recorded model comparison is specific to its dataset, prompts, model versions, hardware/runtime, and inference provider.
- Experimental prompt comparisons use a stratified sample and are exploratory; they do not establish a general model ranking.
- Full results cannot be regenerated without rerunning model inference, which may require additional software, credentials, or quota.
- This project is an academic benchmark, not a production question-answering system.
