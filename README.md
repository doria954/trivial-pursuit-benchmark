# Trivial Pursuit AI Benchmark

A data-engineering and model-evaluation project comparing language-model answers on 5,299 multiple-choice and true/false questions from OpenTDB.

## Recruiter overview

### The challenge
Model scores are easy to quote but difficult to compare fairly. This project evaluates models on the same questions and examines answer format, category, difficulty, response time, answer position, and prompt strategy.

### My contribution
I built the question-processing pipeline, experiment runner, evaluation logic, dbt models and tests, statistical-analysis layer, and Streamlit dashboards. The design separates the primary benchmark from exploratory prompt experiments and records limitations alongside results.

### Skills
Python · data engineering · Parquet · DuckDB · dbt · statistical analysis · local LLM inference · Streamlit · reproducible experiments

### Recorded results
| Primary run | Correct | Accuracy | Mean latency | Technical errors |
| --- | ---: | ---: | ---: | ---: |
| Gemma 3 1B, local Ollama | 2,207 / 5,299 | 41.65% | 3.50 s | 0 |
| Gemma 4 12B, remote inference | 3,771 / 5,299 | 71.16% | 1.54 s | 0 |

Gemma 4 produced 5,280 valid-format answers of 5,299 (99.64%); 19 invalid-format answers counted as incorrect. The last recorded dbt validation, 26 November 2026, completed 17 models and 79 tests. Four exploratory prompt strategies each contain 500 evaluations and are not mixed into the primary scores. These figures are run-specific, not a general model ranking.

### Dashboard preview
No authentic screenshot is stored in the repository. I have not substituted a mock-up for the Streamlit dashboard.

## Technical overview

### Architecture
```mermaid
flowchart LR
  A[OpenTDB questions] --> B[Bronze CSV]
  C[Local model answers] --> D[Bronze answers CSV]
  B --> E[Silver OBT Parquet]
  D --> E
  E --> F[dbt staging]
  F --> G[dbt intermediate]
  G --> H[dbt marts]
  H --> I[(DuckDB)]
  I --> J[Streamlit dashboards]
  G --> K[Statistical analysis]
  K --> I
```

### Method and technologies
Python and pandas handle collection, cleaning, stable question identifiers, benchmark execution, and statistical analysis. Parquet with Zstandard stores the unified analytical table; DuckDB stores local results. dbt is organized as staging → intermediate → marts. Exact-match scoring separates correct, incorrect, invalid-format, and technical-error responses. Model scores use the same 5,299 question IDs. Prompt experiments use a reproducible 500-question stratified sample and report weighted and unweighted measures separately.

### Code structure
- `src/`: collection, cleaning, benchmark execution, experiment design, Silver construction, and statistics.
- `dbt_project/models/`: staging, intermediate, mart SQL, and data tests.
- `dashboard/`: multi-page and single-page Streamlit applications.
- `data/bronze/questions_raw.csv`: attributed OpenTDB source.
- `documentation/`: architecture, decisions, status, and dashboard specifications.

### Install, build, and test
Requires Python 3.13 and packages in `requirements.txt`.
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```
The public checkout includes questions, not the complete answer set or generated DuckDB database. Provide a compatible local `data/bronze/answers.csv` with the expected schema and 12,598 rows before rebuilding:
```bash
python src/build_silver_obt.py
dbt build --project-dir dbt_project --profiles-dir dbt_project --vars '{"enable_experimental_models": true}'
streamlit run dashboard/app.py
```
The single-page dashboard runs with `streamlit run dashboard/single_page.py`. The last recorded dbt run passed 79 tests; a clean rerun requires the local answer data.

### Data rights and preserved history
OpenTDB states its API data are available under [CC BY-SA 4.0](https://opentdb.com/api_config.php), and attribution remains in the project. [Gemma terms](https://ai.google.dev/gemma/terms) state Google claims no rights in generated outputs and make users responsible for subsequent use.

The original Git history is preserved. A historical commit contains a 5,299-row Parquet file of locally generated Gemma 3 answers and OpenTDB-derived prompts; it is absent from the current checkout. A targeted scan found no credentials or personal contact data in reachable text or in that Parquet file. Earlier documentation commits contain environment-specific Linux paths, since cleaned from current files. The current .env.example contains an inference base URL and a blank API-key placeholder; no credential was found. Use only a provider endpoint you are authorized to access.

The repository does not include Gemma weights, remote Gemma 4 answers, the complete 12,598-row reconstructed answer file, or DuckDB results. The Gemma 4 and statistical results are therefore not fully reproducible from this checkout alone. Model comparisons depend on recorded prompts, runtime, and data; exploratory prompt results are not a general ranking. Project code has no declared license.
