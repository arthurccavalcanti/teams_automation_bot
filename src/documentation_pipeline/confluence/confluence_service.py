""""
    - Listagem de serviços/espaços
    - Carregamento de páginas via llamaindex
    - Processamento de perguntas sobre serviços (token count & map reduce)
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from llama_index.readers.confluence import ConfluenceReader

from models.confluence import InfoServico, EspacosConfluence, MapeamentoEspacoRepositorio


from clients.confluence import ConfluenceClient
from clients.llm.client import LiteLLMClient
from clients.llm.prompts import (
    SERVICE_CONTEXT_MAP_SYSTEM_PROMPT,
    SERVICE_CONTEXT_MAP_USER_PROMPT,
    SERVICE_INFO_SYSTEM_PROMPT,
    SERVICE_INFO_USER_PROMPT,
)
from clients.llm.tokens import count_tokens, model_max_input_tokens
from teams_automation_bot.config import Settings

from documentation_pipeline.utils.utils_confluence import get_page_id_from_url
from documentation_pipeline.confluence.mapeamentos_confluence import carregar_mapeamentos_espacos
from parsers.confluence_parser import parse_mapeamento_servicos


logger = logging.getLogger(__name__)


@dataclass
class ServiceQueryResult:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


def listar_espacos_por_repositorios(*, confluence: ConfluenceClient,
                                    settings: Settings, repos: list[str]) -> EspacosConfluence:

    mapeamentos = carregar_mapeamentos_espacos(confluence, settings)

    mapeamento_por_repo: dict[str, MapeamentoEspacoRepositorio] = {}
    for mapeamento in mapeamentos:
        chave_repo = mapeamento.bitbucket_repo
        mapeamento_por_repo[chave_repo] = mapeamento

    repos_mapeados: list[MapeamentoEspacoRepositorio] = []
    repos_sem_espaco: list[str] = []

    for repo in repos:
        mapeamento = mapeamento_por_repo.get(repo)
        if not mapeamento:
            repos_sem_espaco.append(repo)
        else:
            repos_mapeados.append(mapeamento)

    espacos = confluence.list_spaces()
    # Retira espaços pessoais (cujas chaves começam com ~)
    espacos_filtrados = [espaco for espaco in espacos if not espaco.get("key").strip().startswith("~")]

    mapeados_keys = [m.chave_espaco for m in repos_mapeados]
    espacos_nao_mapeados = [e for e in espacos_filtrados if e.get("key") not in mapeados_keys]

    return EspacosConfluence(
        repositorios_mapeados=repos_mapeados,
        repositorios_nao_mapeados=repos_sem_espaco,
        espacos_disponiveis=espacos_filtrados,
        espacos_nao_mapeados=espacos_nao_mapeados
    )


def listar_servicos(*, confluence: ConfluenceClient, settings: Settings,
                    mapeamentos_selecionados: list[MapeamentoEspacoRepositorio]) -> list[InfoServico]:
    servicos: list[InfoServico] = []
    chave_espacos = [mapeamento.chave_espaco for mapeamento in mapeamentos_selecionados]

    mapeamentos_atualizados = carregar_mapeamentos_espacos(confluence, settings)
    for mapeamento in mapeamentos_atualizados:
        if mapeamento.chave_espaco in chave_espacos:
            page_id = get_page_id_from_url(mapeamento.pagina_mapeamento_servicos)
            page = confluence.get_page(page_id)
            if not page:
                raise ValueError(f"Página de mapeamento de serviços não encontrada para o espaço {mapeamento.chave_espaco}")
            servicos.extend(parse_mapeamento_servicos(page["body"]["storage"]["value"], chave_espaco=mapeamento.chave_espaco))
    return servicos


def listar_todos_servicos(*, confluence_client: ConfluenceClient, settings: Settings) -> list[InfoServico]:
    servicos: list[InfoServico] = []
    mapeamentos_espacos = carregar_mapeamentos_espacos(confluence_client, settings)
    for mapeamento in mapeamentos_espacos:
        page_id = get_page_id_from_url(mapeamento.pagina_mapeamento_servicos)
        page = confluence_client.get_page(page_id)
        if not page:
            raise ValueError(f"Página de mapeamento de serviços não encontrada para o espaço {mapeamento.chave_espaco}")
        servicos.extend(parse_mapeamento_servicos(page["body"]["storage"]["value"], chave_espaco=mapeamento.chave_espaco))
    return servicos


def listar_paginas_nao_mapeadas(*, confluence: ConfluenceClient, chave_espacos: list[str],
                                servicos: list[InfoServico]) -> list[dict[str, str]]:
    mapped_ids: set[str] = set()
    for servico in servicos:
        if servico.chave_espaco in chave_espacos:
            mapped_ids.add(servico.id_servico)
            for pagina in servico.paginas_documentacao:
                mapped_ids.add(pagina.id_pagina)

    paginas_nao_mapeadas: list[dict[str, str]] = []
    for chave_espaco in chave_espacos:
        for pagina in confluence.list_pages_in_space(chave_espaco):
            if pagina["id"] in mapped_ids:
                continue
            paginas_nao_mapeadas.append(pagina)

    return paginas_nao_mapeadas


def carregar_paginas_com_llamaindex(settings: Settings,
                                    page_ids: list[str]) -> list[dict[str, Any]]:
    if not page_ids:
        return []

    docs: list[dict[str, Any]] = []
    try:
        reader = ConfluenceReader(
            base_url=f"{settings.atlassian_base_url}/wiki",
            user_name=settings.atlassian_email,
            password=settings.atlassian_api_token,
        )
        documents = reader.load_data(page_ids=page_ids)
        for doc in documents:
            docs.append(
                {
                    "page_id": str(doc.metadata.get("page_id") or doc.metadata.get("id") or ""),
                    "title": doc.metadata.get("title", ""),
                    "text": doc.text,
                    "metadata": dict(doc.metadata),
                }
            )
        return docs
    except Exception as exc:
        logger.error("Erro ao usar LlamaIndex: %s", exc)
        raise ValueError(f"Erro ao usar LlamaIndex: {exc}") from exc


def _qa_context_token_budget(settings: Settings, question: str) -> int:
    model = settings.litellm_model
    overhead = count_tokens(SERVICE_INFO_SYSTEM_PROMPT, model)
    overhead += count_tokens(
        SERVICE_INFO_USER_PROMPT.format(context="", question=question),
        model,
    )
    return max(2048, model_max_input_tokens(model) - overhead - settings.reserved_completion_tokens)


def _compress_context_parts(
    settings: Settings,
    llm: LiteLLMClient,
    context_parts: list[str],
    max_tokens: int,
) -> tuple[str, int, int]:
    model = settings.litellm_model
    prompt_total = 0
    completion_total = 0
    chunks: list[str] = []
    current = ""
    current_tokens = 0

    for part in context_parts:
        part_tokens = count_tokens(part, model)
        if part_tokens > max_tokens:
            part = part[: max(1, len(part) * max_tokens // max(part_tokens, 1))]
            part_tokens = count_tokens(part, model)

        if current_tokens + part_tokens > max_tokens and current:
            chunks.append(current)
            current = part
            current_tokens = part_tokens
        else:
            current = f"{current}\n\n{part}".strip() if current else part
            current_tokens = count_tokens(current, model)

    if current:
        chunks.append(current)

    if len(chunks) <= 1:
        return chunks[0] if chunks else "", prompt_total, completion_total

    summaries: list[str] = []
    for chunk in chunks:
        res = llm.complete(
            system=SERVICE_CONTEXT_MAP_SYSTEM_PROMPT,
            user=SERVICE_CONTEXT_MAP_USER_PROMPT.format(chunk=chunk),
        )
        summaries.append(res.content)
        prompt_total += res.prompt_tokens
        completion_total += res.completion_tokens

    return "\n\n".join(summaries), prompt_total, completion_total


def query_about_service(
    settings: Settings,
    docs: list[dict[str, Any]],
    prompt: str | None,
) -> ServiceQueryResult:
    question = (prompt or "").strip()
    if not question:
        return ServiceQueryResult(text="Informe uma pergunta sobre o serviço escolhido.")

    if not docs:
        return ServiceQueryResult(text="Não há conteúdo de documentação disponível para responder à pergunta.")

    context_parts: list[str] = []
    for doc in docs:
        title = str(doc.get("title") or "Sem título")
        text = str(doc.get("text") or "").strip()
        if text:
            context_parts.append(f"### {title}\n{text}")

    if not context_parts:
        return ServiceQueryResult(
            text="As páginas associadas ao serviço não possuem conteúdo legível para consulta."
        )

    llm = LiteLLMClient(settings)
    model = settings.litellm_model
    budget = _qa_context_token_budget(settings, question)
    full_context = "\n\n".join(context_parts)
    full_user = SERVICE_INFO_USER_PROMPT.format(context=full_context, question=question)

    prompt_tokens = 0
    completion_tokens = 0

    max_prompt = model_max_input_tokens(model) - settings.reserved_completion_tokens
    prompt_size = count_tokens(SERVICE_INFO_SYSTEM_PROMPT, model) + count_tokens(full_user, model)
    if prompt_size <= max_prompt:
        context = full_context
    else:
        context, prompt_tokens, completion_tokens = _compress_context_parts(
            settings,
            llm,
            context_parts,
            max_tokens=max(1024, budget // 2),
        )

    result = llm.complete(
        system=SERVICE_INFO_SYSTEM_PROMPT,
        user=SERVICE_INFO_USER_PROMPT.format(context=context, question=question),
    )
    prompt_tokens += result.prompt_tokens
    completion_tokens += result.completion_tokens

    text = result.content.strip() or "Não foi possível gerar uma resposta."
    return ServiceQueryResult(
        text=text,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )
