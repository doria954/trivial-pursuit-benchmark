{{ config(materialized='table') }}

select
    responses.*,
    case
        when technical_error is not null then 'technical_error'
        when coalesce(format_valid, false) = false then 'format_invalid'
        when coalesce(letter_valid, false) = false then 'invalid_letter'
        when coalesce(ai_correct, false) then 'correct'
        else 'incorrect_answer'
    end as evaluation_status
from {{ ref('stg_experiment_responses') }} as responses
