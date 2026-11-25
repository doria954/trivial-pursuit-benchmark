{% macro benchmark_metrics(dataset_questions_expression) %}
    count(*) as response_records,
    count(*) filter (where not is_technical_error) as completed_responses,
    count(distinct question_id) as attempted_questions,
    count(distinct question_id) filter (where not is_technical_error) as evaluated_questions,
    sum(case when is_correct then 1 else 0 end) as correct_answers,
    sum(case when is_incorrect_answer then 1 else 0 end) as incorrect_answers,
    sum(case when is_format_invalid then 1 else 0 end) as invalid_format_answers,
    sum(case when is_technical_error then 1 else 0 end) as technical_errors,
    {{ dataset_questions_expression }} as dataset_questions,
    avg(
        1.0 / (array_length(incorrect_answers) + 1.0)
    ) filter (where not is_technical_error) as random_baseline_accuracy,
    round(
        sum(case when is_correct then 1 else 0 end)::double
        / nullif(count(*) filter (where not is_technical_error), 0),
        6
    ) as accuracy,
    round(
        sum(case when is_correct then 1 else 0 end)::double
        / nullif(count(*) filter (where not is_technical_error), 0)
        - avg(1.0 / (array_length(incorrect_answers) + 1.0))
            filter (where not is_technical_error),
        6
    ) as accuracy_minus_random_baseline,
    round(
        count(*) filter (where evaluation_status in ('correct', 'incorrect_answer'))::double
        / nullif(count(*) filter (where not is_technical_error), 0),
        6
    ) as format_compliance_rate,
    round(
        count(distinct question_id) filter (where not is_technical_error)::double
        / nullif({{ dataset_questions_expression }}, 0),
        6
    ) as dataset_coverage_rate,
    round(
        sum(case when is_technical_error then 1 else 0 end)::double
        / nullif(count(*), 0),
        6
    ) as technical_error_rate
{% endmacro %}
