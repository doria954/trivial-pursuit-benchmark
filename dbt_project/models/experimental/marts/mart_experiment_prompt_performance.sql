{{ config(materialized='table') }}

select
    experiment_id,
    source_sha256,
    sample_question_ids_sha256,
    model_name,
    prompt_id,
    prompt_version,
    count(*) as saved_responses,
    count(*) filter (where technical_error is null) as completed_responses,
    count(*) filter (where eligible_for_confirmatory_analysis) as confirmatory_responses,
    count(*) filter (where technical_error is not null) as technical_errors,
    count(*) filter (where format_valid) as format_valid_responses,
    count(*) filter (where letter_valid) as valid_letter_responses,
    count(*) filter (where ai_correct) as correct_responses,
    sum(sampling_weight) filter (where eligible_for_confirmatory_analysis) as confirmatory_weight,
    sum(sampling_weight) filter (where eligible_for_confirmatory_analysis and ai_correct)
        / nullif(sum(sampling_weight) filter (where eligible_for_confirmatory_analysis), 0)
        as weighted_accuracy,
    sum(
        sampling_weight
        / case
            when question_type = 'boolean' then 2.0
            else array_length(incorrect_answers) + 1.0
          end
    ) filter (where eligible_for_confirmatory_analysis)
        / nullif(sum(sampling_weight) filter (where eligible_for_confirmatory_analysis), 0)
        as theoretical_random_accuracy,
    count(*) filter (where eligible_for_confirmatory_analysis and ai_correct)::double
        / nullif(count(*) filter (where eligible_for_confirmatory_analysis), 0)
        as raw_sample_accuracy
from {{ ref('int_experiment_results') }}
group by
    experiment_id, source_sha256, sample_question_ids_sha256,
    model_name, prompt_id, prompt_version
