{{ config(materialized='table') }}

with joined as (
    select
        r.*,
        q.category,
        q.difficulty,
        q.question_type,
        q.question,
        q.correct_answer,
        q.incorrect_answers
    from {{ ref('stg_experiment_responses') }} as r
    inner join {{ ref('stg_questions') }} as q using (question_id)
)
select
    joined.*,
    case
        when technical_error is not null then 'technical_error'
        when coalesce(format_valid, false) = false then 'format_invalid'
        when coalesce(letter_valid, false) = false then 'invalid_letter'
        when coalesce(ai_correct, false) then 'correct'
        else 'incorrect_answer'
    end as evaluation_status
from joined
