from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from litellm import completion

from teams_automation_bot.config import Settings
from clients.llm.cursor import CursorAgentClient, is_cursor_provider

class CompletionResult(BaseModel):
    content: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int

class LiteLLMClient:

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._completion = completion
        # Cursor não tem /chat/completions: usa o Cursor SDK
        self._cursor = CursorAgentClient(settings) if is_cursor_provider(settings) else None

    def complete(self, *, system: str, user: str) -> CompletionResult:
        if self._cursor is not None:
            return self._cursor.complete(system=system, user=user)

        kwargs: dict[str, Any] = {
            "model": self._settings.litellm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self._settings.litellm_temperature,
        }
        
        if self._settings.litellm_api_base:
            kwargs["api_base"] = self._settings.litellm_api_base
        if self._settings.litellm_api_key:
            kwargs["api_key"] = self._settings.litellm_api_key

        response = self._completion(**kwargs)
        
        usage = response.usage
        
        return CompletionResult(
            content=response.choices[0].message.content or "",
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
            total_tokens=usage.total_tokens if usage else 0,
        )
