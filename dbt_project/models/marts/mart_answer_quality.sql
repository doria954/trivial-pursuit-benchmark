{{ config(materialized='table') }}

with quality_counts as (
    select
        model_name,
        provider,
        runtime,
        execution_concurrency,
        thinking_enabled,
        prompt_id,
        evaluation_status,
        count(*) as responses
    from {{ ref('int_benchmark_results') }}
    group by
        model_name, provider, runtime, execution_concurrency,
        thinking_enabled, prompt_id, evaluation_status
)
select
    *,
    round(
        responses::double
        / nullif(sum(responses) over (
            partition by model_name, provider, runtime, execution_concurrency,
                         thinking_enabled, prompt_id
        ), 0),
        6
    ) as response_share
from quality_counts
