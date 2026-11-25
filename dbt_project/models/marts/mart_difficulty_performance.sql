{{ config(materialized='table') }}

with dimension_sizes as (
    select difficulty, count(distinct question_id) as dataset_questions
    from {{ ref('stg_questions') }}
    group by difficulty
)
select
    r.model_name,
    r.provider,
    r.runtime,
    r.execution_concurrency,
    r.thinking_enabled,
    r.prompt_id,
    r.difficulty,
    {{ benchmark_metrics('d.dataset_questions') }}
from {{ ref('int_benchmark_results') }} as r
inner join dimension_sizes as d using (difficulty)
group by
    r.model_name, r.provider, r.runtime, r.execution_concurrency,
    r.thinking_enabled, r.prompt_id, r.difficulty, d.dataset_questions
