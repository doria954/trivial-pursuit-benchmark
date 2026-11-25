{{ config(materialized='table') }}

with responses as (
    select
        'complete' as analysis_scope,
        cast(null as varchar) as experiment_id,
        question_id,
        model_name,
        prompt_id,
        category,
        difficulty,
        question_type,
        correct_answer,
        incorrect_answers,
        prompt_text,
        ai_answer as raw_response,
        case
            when format_valid
                 and regexp_matches(
                     regexp_replace(regexp_replace(upper(ai_answer), '^[[:space:]]+', ''), '[[:space:]]+$', ''),
                     '^[A-D]$'
                 )
                then regexp_replace(regexp_replace(upper(ai_answer), '^[[:space:]]+', ''), '[[:space:]]+$', '')
            else null
        end as selected_letter,
        format_valid,
        ai_correct as is_correct,
        technical_error,
        1.0 as sampling_weight
    from {{ ref('int_benchmark_results') }}
    where prompt_text is not null

    union all

    select
        'experiment' as analysis_scope,
        experiment_id,
        question_id,
        model_name,
        prompt_id,
        category,
        difficulty,
        question_type,
        correct_answer,
        incorrect_answers,
        prompt_text,
        raw_response,
        case
            when format_valid and letter_valid and regexp_matches(upper(trim(interpreted_answer)), '^[A-D]$')
                then upper(trim(interpreted_answer))
            else null
        end as selected_letter,
        format_valid,
        ai_correct as is_correct,
        technical_error,
        sampling_weight
    from {{ ref('int_experiment_results') }}
    where prompt_text is not null
),
question_blocks as (
    select
        *,
        list_extract(string_split(prompt_text, 'Question:'), -1) as final_question
    from responses
),
option_blocks as (
    select
        *,
        list_extract(string_split(final_question, 'Options:'), -1) as option_block
    from question_blocks
),
options as (
    select
        analysis_scope,
        experiment_id,
        question_id,
        model_name,
        prompt_id,
        category,
        difficulty,
        question_type,
        correct_answer,
        incorrect_answers,
        raw_response,
        selected_letter,
        format_valid,
        is_correct,
        technical_error,
        sampling_weight,
        line,
        substr(line, 1, 1) as option_letter,
        trim(substr(line, 4)) as option_answer
    from option_blocks,
         unnest(string_split(option_block, chr(10))) as lines(line)
    where regexp_matches(line, '^[A-D][)] ')
),
positions as (
    select
        analysis_scope,
        experiment_id,
        question_id,
        model_name,
        prompt_id,
        category,
        difficulty,
        question_type,
        correct_answer,
        incorrect_answers,
        raw_response,
        selected_letter,
        format_valid,
        is_correct,
        technical_error,
        sampling_weight,
        option_letter,
        option_answer,
        count(*) over (
            partition by analysis_scope, experiment_id, question_id, model_name, prompt_id
        ) as choice_count,
        count(*) filter (
            where lower(option_answer) = lower(trim(correct_answer))
        ) over (
            partition by analysis_scope, experiment_id, question_id, model_name, prompt_id
        ) as correct_option_matches,
        min(option_letter) filter (
            where lower(option_answer) = lower(trim(correct_answer))
        ) over (
            partition by analysis_scope, experiment_id, question_id, model_name, prompt_id
        ) as correct_letter
    from options
)
select distinct
    analysis_scope,
    experiment_id,
    question_id,
    model_name,
    prompt_id,
    category,
    difficulty,
    question_type,
    raw_response,
    selected_letter,
    format_valid,
    is_correct,
    technical_error,
    sampling_weight,
    correct_letter,
    ascii(correct_letter) - ascii('A') + 1 as correct_position,
    choice_count,
    correct_option_matches,
    case
        when selected_letter is not null then ascii(selected_letter) - ascii('A') + 1
        else null
    end as selected_position,
    correct_option_matches = 1 and choice_count in (2, 4) as position_reconstructed
from positions
where option_letter = correct_letter
