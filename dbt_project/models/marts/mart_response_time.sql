{{ config(materialized='table') }}

select
    model_name,
    provider,
    runtime,
    execution_concurrency,
    thinking_enabled,
    execution_conditions,
    prompt_id,
    count(response_time_seconds) filter (where not is_technical_error) as timed_responses,
    round(avg(response_time_seconds) filter (where not is_technical_error), 6)
        as mean_response_time_seconds,
    round(median(response_time_seconds) filter (where not is_technical_error), 6)
        as median_response_time_seconds,
    round(
        quantile_cont(response_time_seconds, 0.95) filter (where not is_technical_error),
        6
    ) as p95_response_time_seconds
from {{ ref('int_benchmark_results') }}
group by
    model_name, provider, runtime, execution_concurrency,
    thinking_enabled, execution_conditions, prompt_id
