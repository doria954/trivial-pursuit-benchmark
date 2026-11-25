{{ config(materialized='table') }}

select
    cast(question_id as varchar) as question_id,
    cast(model_name as varchar) as model_name,
    cast(prompt_id as varchar) as prompt_id,
    cast(prompt_text as varchar) as prompt_text,
    cast(ai_answer as varchar) as ai_answer,
    cast(ai_correct as boolean) as ai_correct,
    cast(format_valid as boolean) as format_valid,
    try_cast(response_time as double) as response_time_seconds,
    cast(error as varchar) as technical_error,
    try_cast(evaluated_at as timestamptz) as evaluated_at,
    cast('Ollama' as varchar) as provider,
    cast('Ollama local' as varchar) as runtime,
    cast(1 as integer) as execution_concurrency,
    cast(null as boolean) as thinking_enabled,
    cast('temperature=0; num_ctx=1024; num_predict=8; OLLAMA_NUM_PARALLEL=1' as varchar)
        as execution_conditions,
    try_cast(finish_reason as varchar) as finish_reason,
    try_cast(completion_tokens as bigint) as completion_tokens,
    try_cast(reasoning_tokens as bigint) as reasoning_tokens
from {{ source('silver_snapshot', 'ai_responses_local') }}

union all

select
    cast(question_id as varchar) as question_id,
    cast(model_name as varchar) as model_name,
    cast(prompt_id as varchar) as prompt_id,
    cast(prompt_text as varchar) as prompt_text,
    cast(ai_answer as varchar) as ai_answer,
    cast(ai_correct as boolean) as ai_correct,
    cast(format_valid as boolean) as format_valid,
    try_cast(response_time as double) as response_time_seconds,
    cast(error as varchar) as technical_error,
    try_cast(evaluated_at as timestamptz) as evaluated_at,
    cast('LM Studio' as varchar) as provider,
    cast('LM Studio distant' as varchar) as runtime,
    cast(2 as integer) as execution_concurrency,
    cast(false as boolean) as thinking_enabled,
    cast('temperature=0; max_tokens=64; reasoning_effort=none; '
        || 'chat_template_kwargs.enable_thinking=false' as varchar) as execution_conditions,
    try_cast(finish_reason as varchar) as finish_reason,
    try_cast(completion_tokens as bigint) as completion_tokens,
    try_cast(reasoning_tokens as bigint) as reasoning_tokens
from {{ source('silver_snapshot', 'ai_responses_remote') }}
