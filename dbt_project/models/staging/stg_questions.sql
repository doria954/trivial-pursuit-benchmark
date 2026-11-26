{{ config(materialized='table') }}

select distinct
    cast(question_id as varchar) as question_id,
    cast(category as varchar) as category,
    cast(difficulty as varchar) as difficulty,
    cast(type as varchar) as question_type,
    cast(question as varchar) as question,
    cast(correct_answer as varchar) as correct_answer,
    cast(incorrect_answers as varchar[]) as incorrect_answers
from {{ source('silver_obt', 'answers') }}
