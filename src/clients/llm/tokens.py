from __future__ import annotations

from litellm import decode, encode, get_model_info, token_counter

from teams_automation_bot.config import Settings


# Aproximação usada se o tokenizer do LiteLLM falhar para o modelo (ex.: ids do Cursor).
_CHARS_PER_TOKEN = 4


def count_tokens(text: str, model: str) -> int:
    if not text:
        return 0
    try:
        return token_counter(model=model, text=text)
    except Exception:
        return max(1, len(text) // _CHARS_PER_TOKEN)


def truncate_to_token_limit(text: str, model: str, max_tokens: int) -> str:
    if max_tokens <= 0:
        return ""
    try:
        tokens = encode(model=model, text=text)
    except Exception:
        return text[: max_tokens * _CHARS_PER_TOKEN]
    if len(tokens) <= max_tokens:
        return text
    return decode(model=model, tokens=tokens[:max_tokens])


def model_max_input_tokens(model: str) -> int:
    try:
        info = get_model_info(model=model)
        if info:
            for key in ("max_input_tokens", "max_tokens"):
                val = info.get(key)
                if val:
                    return int(val)
    except Exception:
        pass
    return 128_000


def diff_chunk_token_threshold(settings: Settings) -> int:
    from clients.llm.prompts import MAP_SYSTEM_PROMPT, MAP_USER_PROMPT

    max_in = model_max_input_tokens(settings.litellm_model)
    overhead = count_tokens(MAP_SYSTEM_PROMPT, settings.litellm_model)
    overhead += count_tokens(
        MAP_USER_PROMPT.format(chunk=""),
        settings.litellm_model,
    )
    threshold = max_in - overhead - settings.reserved_completion_tokens
    return max(1024, threshold)
