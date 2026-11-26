{{ config(materialized='table') }}

select
    cast(question_id as varchar) as question_id,
    cast(model_name as varchar) as model_name,
    cast(prompt_id as varchar) as prompt_id,
    cast(prompt_text as varchar) as prompt_text,
    cast(response_raw as varchar) as ai_answer,
    cast(ai_correct as boolean) as ai_correct,
    cast(format_valid as boolean) as format_valid,
    try_cast(response_time as double) as response_time_seconds,
    cast(error as varchar) as technical_error,
    try_cast(evaluated_at as timestamptz) as evaluated_at,
    cast(case when inference_provider = 'Ollama' then 'Ollama' else 'LM Studio' end as varchar) as provider,
    cast(case when inference_provider = 'Ollama' then 'Ollama local' else 'LM Studio distant' end as varchar) as runtime,
    cast(case when inference_provider = 'Ollama' then 1 else 2 end as integer) as execution_concurrency,
    cast(case when inference_provider = 'Ollama' then null else false end as boolean) as thinking_enabled,
    cast(case
        when inference_provider = 'Ollama'
            then 'temperature=0; num_ctx=1024; num_predict=8; OLLAMA_NUM_PARALLEL=1'
        else 'temperature=0; max_tokens=64; reasoning_effort=none; '
            || 'chat_template_kwargs.enable_thinking=false'
    end as varchar) as execution_conditions,
    try_cast(finish_reason as varchar) as finish_reason,
    try_cast(completion_tokens as bigint) as completion_tokens,
    try_cast(reasoning_tokens as bigint) as reasoning_tokens,
    cast(category as varchar) as category,
    cast(difficulty as varchar) as difficulty,
    cast(type as varchar) as question_type,
    cast(question as varchar) as question,
    cast(correct_answer as varchar) as correct_answer,
    cast(incorrect_answers as varchar[]) as incorrect_answers
from {{ source('silver_obt', 'answers') }}
where evaluation_scope = 'benchmark_principal'
