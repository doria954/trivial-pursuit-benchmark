{{ config(materialized='table') }}

with total as (
    select count(distinct question_id) as dataset_questions
    from {{ ref('stg_questions') }}
)
select
    r.model_name,
    r.provider,
    r.runtime,
    r.execution_concurrency,
    r.thinking_enabled,
    r.execution_conditions,
    r.prompt_id,
    {{ benchmark_metrics('total.dataset_questions') }}
from {{ ref('int_benchmark_results') }} as r
cross join total
group by
    r.model_name, r.provider, r.runtime, r.execution_concurrency,
    r.thinking_enabled, r.execution_conditions, r.prompt_id, total.dataset_questions
