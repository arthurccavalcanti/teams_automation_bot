import datetime

from persistence.sqlite import get_conversation_store
from clients.llm.client import LiteLLMClient
from clients.llm.prompts import MAP_SYSTEM_PROMPT, MAP_USER_PROMPT, SYSTEM_PROMPT, build_user_prompt
from clients.llm.tokens import diff_chunk_token_threshold
from models.docs_pipeline import RequestGeracaoDocumento, ResultadoGeracaoDocumento
from teams_automation_bot.config import Settings
from parsers.git_diff_parser import parse_and_chunk_diff


class DocumentationGenerator:

    def __init__(self, settings: Settings, llm: LiteLLMClient | None = None) -> None:
        self._settings = settings
        self._llm = llm or LiteLLMClient(settings)
        self.chunk_token_threshold = diff_chunk_token_threshold(settings)
        self.conversation_store = get_conversation_store()

    def _threshold_exceeded(self, email: str, current_month: str) -> bool:
        usage = self.conversation_store.check_threshold(
            email,
            current_month,
            self._settings.max_token_usage_per_month,
        )
        return bool(usage["exceeded"])

    def generate(self, request: RequestGeracaoDocumento, email: str) -> ResultadoGeracaoDocumento:
        raw_diff = request.mudancas_git.diff_unificado or ""
        diff_chunks = parse_and_chunk_diff(
            raw_diff,
            max_tokens_per_chunk=self.chunk_token_threshold,
            model=self._settings.litellm_model,
        )

        total_prompt_tokens = 0
        total_completion_tokens = 0
        current_month = datetime.date.today().strftime("%Y-%m")

        if len(diff_chunks) > 1:
            chunk_summaries = []
            for chunk in diff_chunks:
                if self._threshold_exceeded(email, current_month):
                    raise ValueError("Limite de uso de tokens atingido")

                map_res = self._llm.complete(
                    system=MAP_SYSTEM_PROMPT,
                    user=MAP_USER_PROMPT.format(chunk=chunk),
                )
                chunk_summaries.append(map_res.content)
                total_prompt_tokens += map_res.prompt_tokens
                total_completion_tokens += map_res.completion_tokens
            final_diff_context = "\n\n".join(chunk_summaries)
        else:
            final_diff_context = (
                diff_chunks[0] if diff_chunks else "Nenhuma mudança de código identificada."
            )

        user_prompt = build_user_prompt(request, final_diff_context)
        if self._threshold_exceeded(email, current_month):
            raise ValueError("Limite de uso de tokens atingido")

        final_res = self._llm.complete(system=SYSTEM_PROMPT, user=user_prompt)
        total_prompt_tokens += final_res.prompt_tokens
        total_completion_tokens += final_res.completion_tokens

        body = _strip_markdown_fences(final_res.content.strip())
        resumo_mudancas = body.replace("\n", " ")[:280]
        if len(body) > 280:
            resumo_mudancas += "…"
        title = request.titulo_pagina or request.id_servico or f"Documentação do ticket {request.ticket_key}"

        return ResultadoGeracaoDocumento(
            titulo=title,
            body_storage=body,
            resumo_mudancas=resumo_mudancas,
            model=self._settings.litellm_model,
            prompt_tokens=total_prompt_tokens,
            completion_tokens=total_completion_tokens,
            total_tokens=total_prompt_tokens + total_completion_tokens,
        )


def _strip_markdown_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped
