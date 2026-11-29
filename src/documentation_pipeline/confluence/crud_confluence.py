from __future__ import annotations

import logging
from typing import Any

from clients.confluence import ConfluenceClient
from clients.llm.doc_generator import DocumentationGenerator
from teams_automation_bot.config import Settings
from models.bitbucket import MudancasGit
from models.docs_pipeline import (
    PipelineRun,
    RequestCriacaoEspaco,
    RequestCriacaoPagina,
    RequestCriacaoServico,
    RequestGeracaoDocumento,
)
from models.confluence import (
    InfoPaginaDocumentacao,
    InfoServico,
    MapeamentoEspacoRepositorio,
)

from documentation_pipeline.confluence.confluence_service import carregar_paginas_com_llamaindex
from documentation_pipeline.confluence.mapeamentos_confluence import (
    adicionar_mapeamento_espaco,
    adicionar_mapeamento_pagina,
    adicionar_mapeamento_servico,
    criar_pagina_mapeamento_servicos,
    get_pagina_mapeamento_servicos,
)
from documentation_pipeline.utils.utils_confluence import (
    draft_page_body,
    draft_page_title,
    page_view_url,
    storage_body_from_text,
)
from persistence.sqlite import get_conversation_store


logger = logging.getLogger(__name__)


def criar_espacos(confluence: ConfluenceClient, settings: Settings,
                  run: PipelineRun, requests_criacao: list[RequestCriacaoEspaco]) -> PipelineRun:
    if not run.espacos_confluence:
        raise ValueError("(criar_espacos) Espaços Confluence indisponíveis")

    for item in requests_criacao:
        try:
            espaco = confluence.create_space(
                key=item.novo_espaco_chave,
                name=item.novo_espaco_titulo,
                description=item.novo_espaco_descricao,
            )
            pagina_mapeamento_url = criar_pagina_mapeamento_servicos(confluence, settings, espaco["key"])

            novo_mapeamento = MapeamentoEspacoRepositorio(
                chave_espaco=espaco["key"],
                url_espaco=f"{settings.atlassian_base_url}/wiki/spaces/{espaco['key']}",
                bitbucket_repo=item.novo_espaco_repo,
                url_bitbucket_repo=f"https://bitbucket.org/{settings.bitbucket_workspace}/{item.novo_espaco_repo}",
                pagina_mapeamento_servicos=pagina_mapeamento_url,
                notas="",
            )
            adicionar_mapeamento_espaco(confluence, settings, novo_mapeamento)
            run.espacos_confluence.repositorios_mapeados.append(novo_mapeamento)
            if item.novo_espaco_repo in run.espacos_confluence.repositorios_nao_mapeados:
                run.espacos_confluence.repositorios_nao_mapeados.remove(item.novo_espaco_repo)
        except Exception as exc:
            msg = f"Erro ao criar espaço {item.novo_espaco_titulo}: {exc}"
            logger.error(msg)
            raise ValueError(msg) from exc

    return run


def criar_servicos(confluence: ConfluenceClient, settings: Settings,
                   requests_criacao: list[RequestCriacaoServico]) -> list[str]:
    ids_servicos_criados: list[str] = []

    for request in requests_criacao:
        try:
            pagina_mapeamento = get_pagina_mapeamento_servicos(
                confluence, settings, request.chave_espaco
            )
            chave_espaco_pagina = (
                (pagina_mapeamento.get("space") or {}).get("key") or request.chave_espaco
            )
            service_page = criar_pagina_servico(
                confluence,
                chave_espaco=chave_espaco_pagina,
                titulo=request.titulo,
                descricao=request.descricao,
                labels=request.labels,
                parent_id=pagina_mapeamento["id"],
            )
            adicionar_mapeamento_servico(
                confluence,
                settings,
                request.chave_espaco,
                InfoServico(
                    id_servico=service_page["id"],
                    titulo=request.titulo,
                    descricao_servico=request.descricao,
                    chave_espaco=request.chave_espaco,
                    labels=request.labels,
                ),
            )
            ids_servicos_criados.append(service_page["id"])
        except Exception as exc:
            msg = f"Erro ao criar serviço {request.titulo}: {exc}"
            logger.error(msg)
            raise ValueError(msg) from exc

    return ids_servicos_criados


def criar_paginas_documentacao(confluence: ConfluenceClient, settings: Settings,
                               requests_criacao: list[RequestCriacaoPagina]) -> list[str]:
    ids_paginas_criadas: list[str] = []

    for request in requests_criacao:
        try:
            if not request.id_servico:
                raise ValueError(f"Serviço pai obrigatório para criar a página {request.titulo}")
            pagina_servico = confluence.get_page(request.id_servico)
            chave_espaco_pagina = (
                (pagina_servico.get("space") or {}).get("key") or request.chave_espaco
            )
            page = confluence.create_page(
                chave_espaco=chave_espaco_pagina,
                titulo=request.titulo,
                body_storage=storage_body_from_text(request.descricao),
                parent_id=request.id_servico,
            )
            if request.labels:
                confluence.add_labels(page["id"], request.labels)
            ids_paginas_criadas.append(page["id"])

            if request.id_servico:
                adicionar_mapeamento_pagina(
                    confluence,
                    settings,
                    request.chave_espaco,
                    request.id_servico,
                    InfoPaginaDocumentacao(
                        id_pagina=page["id"],
                        titulo_pagina=page["title"],
                        descricao_pagina=request.descricao or page["title"],
                        url_pagina=page_view_url(settings.atlassian_base_url, page["id"]),
                    ),
                )
        except Exception as exc:
            msg = f"Erro ao criar página {request.titulo}: {exc}"
            logger.error(msg)
            raise ValueError(msg) from exc

    return ids_paginas_criadas


def associar_paginas_existentes(confluence: ConfluenceClient, settings: Settings,
                                associacoes: list[dict[str, str]]) -> None:
    for associacao in associacoes:
        page = confluence.get_page(associacao["id_pagina"])
        adicionar_mapeamento_pagina(
            confluence,
            settings,
            associacao["chave_espaco"],
            associacao["id_servico"],
            InfoPaginaDocumentacao(
                id_pagina=page["id"],
                titulo_pagina=page["title"],
                descricao_pagina=associacao.get("descricao") or page["title"],
                url_pagina=page_view_url(settings.atlassian_base_url, page["id"]),
            ),
        )


def criar_pagina_servico(
    confluence: ConfluenceClient,
    *,
    chave_espaco: str,
    titulo: str,
    descricao: str,
    labels: list[str] | None = None,
    parent_id: str | None = None,
) -> dict[str, Any]:
    page = confluence.create_page(
        chave_espaco=chave_espaco,
        titulo=titulo,
        body_storage=storage_body_from_text(descricao),
        parent_id=parent_id,
    )
    if labels:
        confluence.add_labels(page["id"], labels)
    return page


# ===================
#     RASCUNHOS
# ===================

def criar_rascunhos(
    confluence: ConfluenceClient,
    settings: Settings,
    run: PipelineRun,
    ids_paginas: list[str],
    generator: DocumentationGenerator,
    email: str,
    *,
    ids_paginas_criadas: set[str] | None = None,
) -> list[str]:
    if not ids_paginas:
        raise ValueError("Nenhuma página selecionada para gerar rascunhos")
    if not run.mudancas_git:
        raise ValueError("Nenhuma mudança de código disponível para gerar rascunhos")

    ids_paginas_criadas = {str(pid) for pid in (ids_paginas_criadas or set())}
    ids_para_carregar = [pid for pid in ids_paginas if str(pid) not in ids_paginas_criadas]
    try:
        loaded = carregar_paginas_com_llamaindex(settings, ids_para_carregar)
    except ValueError:
        loaded = []
    by_id = {str(doc.get("page_id")): doc for doc in loaded if doc.get("page_id")}

    drafts: list[str] = []
    for page_id in ids_paginas:
        page = confluence.get_page(page_id)
        create_new = str(page_id) in ids_paginas_criadas
        doc = by_id.get(str(page_id)) or {}
        existing_body = None
        if not create_new:
            existing_body = doc.get("text") or ((page.get("body") or {}).get("storage") or {}).get("value")

        mudancas_git = _mudancas_para_pagina(run, page)
        servico = _servico_da_pagina(run, str(page_id))
        chave_espaco = ((page.get("space") or {}).get("key")) or (servico.chave_espaco if servico else "")
        parent_id = _parent_id(page) or (servico.id_servico if servico else None)

        result = generator.generate(
            RequestGeracaoDocumento(
                ticket_key=run.jira_ticket.issue_key,
                resumo_ticket=run.jira_ticket.summary,
                descricao_ticket=run.jira_ticket.description,
                id_servico=servico.id_servico if servico else page.get("title"),
                id_pagina=page_id,
                titulo_pagina=page.get("title"),
                corpo_existente=existing_body,
                mudancas_git=mudancas_git,
                is_update=not create_new,
            ),
            email
        )

        try:
            get_conversation_store().record_token_usage(email, result.prompt_tokens, result.completion_tokens)
        except Exception as exc:
            logger.error(f"Erro ao registrar uso de tokens: {exc}")
            
        draft_title = f"{result.titulo} — {run.jira_ticket.issue_key}"
        draft = criar_pagina_rascunho(
            confluence,
            chave_espaco=chave_espaco,
            titulo=draft_title,
            body_storage=result.body_storage,
            parent_id=parent_id,
        )
        drafts.append(draft["id"])

        run.metadata.setdefault("draft_targets", {})[draft["id"]] = {
            "target_page_id": None if create_new else page_id,
            "final_title": page["title"] if not create_new else result.titulo,
            "body_storage": result.body_storage,
            "resumo_mudancas": result.resumo_mudancas,
            "url": page_view_url(settings.atlassian_base_url, draft["id"]),
            "titulo_rascunho": draft.get("title") or draft_page_title(draft_title),
        }
        run.metadata.setdefault("llm_usage", {})[str(page_id)] = {
            "model": result.model,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "total_tokens": result.total_tokens,
        }

    return drafts


def _servico_da_pagina(run: PipelineRun, page_id: str):
    for servico in run.servicos_confluence or []:
        if servico.id_servico == page_id:
            return servico
        for pagina in servico.paginas_documentacao or []:
            if pagina.id_pagina == page_id:
                return servico
    return None


def _parent_id(page: dict[str, Any]) -> str | None:
    ancestors = page.get("ancestors") or []
    if not ancestors:
        return None
    return str(ancestors[-1].get("id")) if ancestors[-1].get("id") else None


def _mudancas_para_pagina(run: PipelineRun, page: dict[str, Any]) -> MudancasGit:
    chave_espaco = ((page.get("space") or {}).get("key")) or ""
    repo = None
    if run.espacos_confluence:
        for mapeamento in run.espacos_confluence.espacos_selecionados or []:
            if mapeamento.chave_espaco == chave_espaco:
                repo = mapeamento.bitbucket_repo
                break
    matches = [
        mudanca for mudanca in run.mudancas_git
        if not repo or mudanca.pr.repo == repo
    ] or list(run.mudancas_git)
    if len(matches) == 1:
        return matches[0]
    first = matches[0]
    return MudancasGit(
        pr=first.pr,
        changed_paths=[path for mudanca in matches for path in mudanca.changed_paths],
        diff_unificado="\n".join(
            mudanca.diff_unificado for mudanca in matches if mudanca.diff_unificado
        ),
        repo_url=first.repo_url,
    )


def criar_pagina_rascunho(
    confluence: ConfluenceClient,
    *,
    chave_espaco: str,
    titulo: str,
    body_storage: str,
    parent_id: str | None = None,
) -> dict[str, Any]:
    return confluence.create_page(
        chave_espaco=chave_espaco,
        titulo=draft_page_title(titulo),
        body_storage=draft_page_body(body_storage),
        parent_id=parent_id,
    )


def publicar_rascunho(
    confluence: ConfluenceClient,
    id_pagina_rascunho: str,
    id_pagina_destino: str | None,
    titulo_final: str,
    body_storage: str,
) -> dict[str, Any]:
    """Publica um rascunho.

    - Com página de destino: atualiza a página de destino com o conteúdo aprovado.
      O rascunho deve ser excluído depois
    - Sem página de destino (página nova): o próprio rascunho é promovido, recebendo
      o título final e o corpo sem o aviso de rascunho.
    """
    if id_pagina_destino:
        target = confluence.get_page(id_pagina_destino)
        return confluence.update_page(
            page_id=id_pagina_destino,
            titulo=target["title"],
            body_storage=body_storage,
            version_number=target["version"]["number"],
            message="Atualização de documentação aprovada",
        )

    draft = confluence.get_page(id_pagina_rascunho)
    chave_espaco = (draft.get("space") or {}).get("key") or ""
    existente = confluence.get_page_by_title(chave_espaco, titulo_final) if chave_espaco else None
    if existente and str(existente.get("id")) != str(id_pagina_rascunho):
        raise ValueError(
            f"Já existe uma página com o título '{titulo_final}' no espaço {chave_espaco} "
            f"(id {existente.get('id')}). Renomeie ou remova essa página e aprove novamente."
        )
    return confluence.update_page(
        page_id=id_pagina_rascunho,
        titulo=titulo_final,
        body_storage=body_storage,
        version_number=draft["version"]["number"],
        message="Página de documentação aprovada",
    )


def excluir_rascunho(confluence: ConfluenceClient, id_pagina_rascunho: str) -> bool:
    """Exclui (move para a lixeira) uma página de rascunho criada pela pipeline.

    Só exclui páginas cujo título ainda começa com o prefixo de rascunho, para nunca
    apagar uma página publicada.
    """
    page = confluence.get_page(id_pagina_rascunho)
    titulo = page.get("title") or ""
    if not titulo.startswith(draft_page_title("")):
        logger.warning("Página %s não é um rascunho da pipeline (%r); não será excluída", id_pagina_rascunho, titulo)
        return False
    confluence.delete_page(id_pagina_rascunho)
    return True
