{{ config(materialized='table') }}

select
    analysis_scope,
    experiment_id,
    model_name,
    prompt_id,
    category,
    difficulty,
    question_type,
    correct_letter,
    correct_position,
    choice_count,
    count(*) as response_records,
    count(*) filter (where technical_error is null) as completed_responses,
    count(*) filter (where technical_error is null and is_correct) as correct_answers,
    count(*) filter (where technical_error is null and not coalesce(is_correct, false)) as incorrect_answers,
    count(*) filter (where technical_error is null and not coalesce(format_valid, false)) as invalid_format_answers,
    count(*) filter (where technical_error is not null) as technical_errors,
    count(*) filter (where selected_letter is not null) as interpretable_letter_answers,
    count(*) filter (where selected_letter = 'A') as selected_a,
    count(*) filter (where selected_letter = 'B') as selected_b,
    count(*) filter (where selected_letter = 'C') as selected_c,
    count(*) filter (where selected_letter = 'D') as selected_d,
    sum(sampling_weight) filter (where technical_error is null) as represented_weight,
    avg(1.0 / choice_count) filter (where technical_error is null) as random_baseline_accuracy,
    sum(case when technical_error is null and is_correct then 1.0 else 0.0 end)
        / nullif(count(*) filter (where technical_error is null), 0) as raw_accuracy,
    sum(sampling_weight * case when technical_error is null and is_correct then 1.0 else 0.0 end)
        / nullif(sum(sampling_weight) filter (where technical_error is null), 0) as weighted_accuracy,
    sum(sampling_weight / choice_count) filter (where technical_error is null)
        / nullif(sum(sampling_weight) filter (where technical_error is null), 0) as weighted_random_baseline,
    (
        sum(sampling_weight * case when technical_error is null and is_correct then 1.0 else 0.0 end)
        - sum(sampling_weight / choice_count) filter (where technical_error is null)
    ) / nullif(sum(sampling_weight) filter (where technical_error is null), 0)
        as weighted_accuracy_minus_random_baseline,
    sum(sampling_weight) filter (where selected_letter is not null) as interpretable_weight
from {{ ref('int_answer_position') }}
group by
    analysis_scope, experiment_id, model_name, prompt_id, category, difficulty,
    question_type, correct_letter, correct_position, choice_count
