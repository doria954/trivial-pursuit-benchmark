{{ config(materialized='table') }}

with prompt_model_counts as (
    select prompt_id, count(distinct model_name) as model_count
    from {{ ref('int_benchmark_results') }}
    where not is_technical_error
    group by prompt_id
),
common_questions as (
    select r.prompt_id, r.question_id
    from {{ ref('int_benchmark_results') }} as r
    inner join prompt_model_counts as c using (prompt_id)
    where not r.is_technical_error
    group by r.prompt_id, r.question_id, c.model_count
    having count(distinct r.model_name) = c.model_count
),
common_metrics as (
    select
        r.model_name,
        r.prompt_id,
        count(distinct r.question_id) as common_questions,
        sum(case when r.is_correct then 1 else 0 end) as common_correct_answers,
        round(
            sum(case when r.is_correct then 1 else 0 end)::double
            / nullif(count(*), 0),
            6
        ) as common_accuracy
    from {{ ref('int_benchmark_results') }} as r
    inner join common_questions as c using (prompt_id, question_id)
    where not r.is_technical_error
    group by r.model_name, r.prompt_id
),
total as (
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
    {{ benchmark_metrics('total.dataset_questions') }},
    coalesce(c.common_questions, 0) as common_questions,
    coalesce(c.common_correct_answers, 0) as common_correct_answers,
    c.common_accuracy
from {{ ref('int_benchmark_results') }} as r
cross join total
left join common_metrics as c using (model_name, prompt_id)
group by
    r.model_name, r.provider, r.runtime, r.execution_concurrency,
    r.thinking_enabled, r.execution_conditions, r.prompt_id,
    total.dataset_questions, c.common_questions, c.common_correct_answers, c.common_accuracy
