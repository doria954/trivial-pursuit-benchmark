{{ config(materialized='table') }}

with dataset_size as (
    select count(distinct question_id) as dataset_questions
    from {{ ref('stg_questions') }}
),
classified as (
    select
        q.question_id,
        q.category,
        q.difficulty,
        q.question_type,
        q.question,
        q.correct_answer,
        q.incorrect_answers,
        r.model_name,
        r.provider,
        r.runtime,
        r.execution_concurrency,
        r.thinking_enabled,
        r.execution_conditions,
        r.prompt_id,
        r.prompt_text,
        r.ai_answer,
        r.ai_correct,
        r.format_valid,
        r.response_time_seconds,
        r.technical_error,
        r.evaluated_at,
        r.finish_reason,
        r.completion_tokens,
        r.reasoning_tokens,
        case
            when r.technical_error is not null then 'technical_error'
            when coalesce(r.format_valid, false) = false then 'format_invalid'
            when coalesce(r.ai_correct, false) then 'correct'
            else 'incorrect_answer'
        end as evaluation_status
    from {{ ref('stg_ai_responses') }} as r
    inner join {{ ref('stg_questions') }} as q using (question_id)
)
select
    classified.*,
    dataset_size.dataset_questions,
    cast(classified.technical_error is not null as boolean) as is_technical_error,
    cast(classified.technical_error is null as boolean) as is_completed,
    cast(classified.evaluation_status = 'correct' as boolean) as is_correct,
    cast(classified.evaluation_status = 'incorrect_answer' as boolean) as is_incorrect_answer,
    cast(classified.evaluation_status = 'format_invalid' as boolean) as is_format_invalid
from classified
cross join dataset_size
