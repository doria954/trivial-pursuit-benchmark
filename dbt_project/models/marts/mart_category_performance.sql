{{ config(materialized='table') }}

with dimension_sizes as (
    select category, count(distinct question_id) as dataset_questions
    from {{ ref('stg_questions') }}
    group by category
)
select
    r.model_name,
    r.provider,
    r.runtime,
    r.execution_concurrency,
    r.thinking_enabled,
    r.prompt_id,
    r.category,
    {{ benchmark_metrics('d.dataset_questions') }}
from {{ ref('int_benchmark_results') }} as r
inner join dimension_sizes as d using (category)
group by
    r.model_name, r.provider, r.runtime, r.execution_concurrency,
    r.thinking_enabled, r.prompt_id, r.category, d.dataset_questions
