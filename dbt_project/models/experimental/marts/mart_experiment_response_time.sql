{{ config(materialized='table') }}

select
    experiment_id,
    model_name,
    prompt_id,
    prompt_version,
    count(response_time_seconds) as timed_responses,
    avg(response_time_seconds) as mean_response_time_seconds,
    quantile_cont(response_time_seconds, 0.50) as p50_response_time_seconds,
    quantile_cont(response_time_seconds, 0.95) as p95_response_time_seconds,
    quantile_cont(response_time_seconds, 0.99) as p99_response_time_seconds
from {{ ref('int_experiment_results') }}
where technical_error is null
  and eligible_for_confirmatory_analysis
group by experiment_id, model_name, prompt_id, prompt_version
