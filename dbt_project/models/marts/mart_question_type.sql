{{ config(materialized='table') }}

with dimension_sizes as (
    select question_type, count(distinct question_id) as dataset_questions
    from {{ ref('stg_questions') }}
    group by question_type
)
select
    r.model_name,
    r.provider,
    r.runtime,
    r.execution_concurrency,
    r.thinking_enabled,
    r.prompt_id,
    r.question_type,
    {{ benchmark_metrics('d.dataset_questions') }}
from {{ ref('int_benchmark_results') }} as r
inner join dimension_sizes as d using (question_type)
group by
    r.model_name, r.provider, r.runtime, r.execution_concurrency,
    r.thinking_enabled, r.prompt_id, r.question_type, d.dataset_questions
