from __future__ import annotations

import logging

from typing import Any, TYPE_CHECKING

from botbuilder.core import TurnContext


from models.docs_pipeline import PipelineRun, PipelineStatus, RequestCriacaoEspaco
from models.confluence import MapeamentoEspacoRepositorio
from models.jira import JiraTicket
from models.bitbucket import MudancasGit


from clients.bitbucket import BitbucketClient
from clients.jira import JiraClient
from clients.confluence import ConfluenceClient
from clients.llm.doc_generator import DocumentationGenerator

from documentation_pipeline.utils.utils_pipeline import (
    as_list,
    parse_associacoes_paginas,
    parse_requests_criacao_paginas,
    parse_requests_criacao_servicos,
    validar_requests_servicos,
    validar_requests_paginas,
    validar_associacoes_paginas,
)
from documentation_pipeline.utils.utils_confluence import page_view_url
from documentation_pipeline.confluence.mapeamentos_confluence import criar_pagina_mapeamento_servicos, adicionar_mapeamento_espaco

from documentation_pipeline.confluence.confluence_service import listar_espacos_por_repositorios, listar_servicos, listar_paginas_nao_mapeadas

from documentation_pipeline.confluence.crud_confluence import (
    associar_paginas_existentes,
    criar_paginas_documentacao,
    criar_rascunhos,
    criar_servicos as criar_servicos_confluence,
    criar_espacos,
    excluir_rascunho,
    publicar_rascunho,
)
from teams_automation_bot.config import get_settings

from persistence.redis_store import get_run_store

from bot_cards.documentation_pipeline_cards import (
    construir_card_prompt_criacao_servicos,
    construir_card_requests_criacao_servicos,
    construir_card_prompt_criacao_paginas,
    construir_card_requests_criacao_paginas,
    construir_card_associacao_paginas,
    construir_card_requests_criacao_espacos,
    construir_card_prompt_criacao_ou_associacao,
    construir_card_associar_espacos_repositorios,
    construir_card_selecao_espacos,
    construir_card_selecao_paginas,
    construir_card_revisao_rascunhos,
)



if TYPE_CHECKING:
    from teams_automation_bot.conversation_manager import ConversationManager

logger = logging.getLogger(__name__)


def formatar_mensagem(titulo: str, linhas: list[str]) -> str:
    """Monta texto para o Teams: título em negrito e uma linha por parágrafo.
    Sem indentação
    """
    return "\n\n".join([f"**{titulo}**", *linhas])


def repos_alterados(mudancas_git: list[MudancasGit]) -> list[str]:
    """Slugs distintos dos repositórios alterados, na ordem em que aparecem."""
    return list(dict.fromkeys(m.pr.repo for m in mudancas_git if m and m.pr and m.pr.repo))


class DocumentationPipeline:

    def __init__(self) -> None:
        self.settings = get_settings()
        self.run_store = get_run_store()
        self.confluence = ConfluenceClient(self.settings)
        self.bitbucket = BitbucketClient(self.settings)
        self.generator = DocumentationGenerator(self.settings)

    def close(self) -> None:
        self.confluence.close()
        self.bitbucket.close()

    def create_run(self, jira_ticket: JiraTicket) -> PipelineRun:
        run = self.run_store.create(jira_ticket=jira_ticket)
        return self.run_store.save(run)

    def cancelar(self, run: PipelineRun) -> PipelineRun:
        run.status = PipelineStatus.CANCELLED
        return self.run_store.save(run)

    # TODO: Tratar exceptions genéricas (e não só ValueError) antes de relançar exceção

    # ====== 1. LISTAR ESPAÇOS ======

    async def handle_listar_espacos(self, run: PipelineRun, conversation_manager: 
                                    ConversationManager, turn_context: TurnContext,
                                    is_admin: bool = False) -> None:
        await turn_context.send_activity("Pipeline iniciada. Buscando mudanças de código...")
        try:
            for pr in run.jira_ticket.pull_requests:
                mudanca = self.bitbucket.build_mudancas_git(pull_request=pr)
                if mudanca:
                    run.mudancas_git.append(mudanca)
            distinct_repos = list({mudanca.repo_url: mudanca for mudanca in run.mudancas_git}.values())
            msg = formatar_mensagem(
                "Repositórios alterados pela atividade:",
                [f"Repositório: [{mudanca.pr.repo}]({mudanca.repo_url})" for mudanca in distinct_repos],
            )
            await turn_context.send_activity(msg)
        except ValueError as exc:
            run.status = PipelineStatus.FAILED
            run = self.run_store.save(run)    
            logger.exception("Erro ao buscar mudanças de código (execução %s)", run.run_id)
            await turn_context.send_activity(f"Erro ao buscar mudanças de código: {exc}")
            return
       
        await turn_context.send_activity("Listando espaços Confluence dos repositórios modificados...")
        try:
            run.espacos_confluence = listar_espacos_por_repositorios(
                confluence=self.confluence,
                settings=self.settings,
                repos=repos_alterados(run.mudancas_git),
            )
            run.status = PipelineStatus.AWAITING_SPACE_SELECTION
            run = self.run_store.save(run)
        except ValueError as exc:
            run.status = PipelineStatus.FAILED
            run = self.run_store.save(run)
            logger.exception("Erro ao listar espaços Confluence (execução %s)", run.run_id)
            await turn_context.send_activity(f"Erro ao listar espaços Confluence: {exc}")
            return

        await self.enviar_card_espacos(run, conversation_manager, turn_context, is_admin)
        return

    async def enviar_card_espacos(self,
                                  run: PipelineRun,
                                  conversation_manager: ConversationManager,
                                  turn_context: TurnContext,
                                  is_admin: bool) -> None:
        nao_mapeados = run.espacos_confluence.repositorios_nao_mapeados
        if not nao_mapeados:
            construir_card_selecao_espacos(run)
            await conversation_manager.send_card(turn_context, run)
            return

        if is_admin or run.espacos_confluence.espacos_nao_mapeados:
            construir_card_prompt_criacao_ou_associacao(run, permitir_criacao=is_admin)
            await conversation_manager.send_card(turn_context, run)
            return

        if run.espacos_confluence.repositorios_mapeados:
            await turn_context.send_activity(
                "Há repositórios sem espaço mapeado e nenhum espaço livre para associar. "
                "Apenas administradores podem criar espaços. "
                "Você pode continuar selecionando os espaços já mapeados."
            )
            construir_card_selecao_espacos(run)
            await conversation_manager.send_card(turn_context, run)
            return

        await turn_context.send_activity(
            "Não há espaços mapeados nem espaços livres para associar aos repositórios alterados. "
            "Peça a um administrador para criar espaços e tente novamente."
        )


    # ====== 2. ASSOCIAR ESPAÇOS A REPOSITÓRIOS ======

    async def handle_associar_espacos_repositorios(self, run: PipelineRun, conversation_manager: ConversationManager, 
                                                   turn_context: TurnContext, user_data: dict[str, Any],
                                                   is_admin: bool = False) -> None:
        await turn_context.send_activity("Atualizando associações entre espaços e repositórios...")
        try:
            run, associacoes = self.processar_associacoes_espacos_repositorios(run, user_data)
        except ValueError as exc:
            await turn_context.send_activity(f"Erro de validação: {exc}")
            construir_card_associar_espacos_repositorios(run, conversation_manager.settings.bitbucket_workspace)
            await conversation_manager.send_card(turn_context, run)
            return

        msg = formatar_mensagem(
            "Associações atualizadas com sucesso:",
            [f"Repositório: {associacao['repo']} -> Espaço: {associacao['espaco']}" for associacao in associacoes],
        )
        await turn_context.send_activity(msg)                

        if not run.espacos_confluence.repositorios_nao_mapeados:
            construir_card_selecao_espacos(run)
        elif is_admin:
            construir_card_requests_criacao_espacos(run)
        elif run.espacos_confluence.espacos_nao_mapeados:
            await turn_context.send_activity(
                "Ainda há repositórios sem espaço mapeado. Apenas administradores podem criar espaços."
            )
            construir_card_prompt_criacao_ou_associacao(run, permitir_criacao=False)
        elif run.espacos_confluence.repositorios_mapeados:
            await turn_context.send_activity(
                "Ainda há repositórios sem espaço mapeado e nenhum espaço livre para associar. "
                "Apenas administradores podem criar espaços. Você pode continuar com os espaços já mapeados."
            )
            construir_card_selecao_espacos(run)
        else:
            await turn_context.send_activity(
                "Não há espaços mapeados nem espaços Confluence livres para associar. "
                "Peça a um administrador para criar espaços e tente novamente."
            )
            return

        await conversation_manager.send_card(turn_context, run)
        return


    def processar_associacoes_espacos_repositorios(self, run: PipelineRun, user_data: dict[str, Any]) -> tuple[PipelineRun, list[dict[str, str]]]:
        associacoes = []
        repos_vistos = set()
        espacos_vistos = set()
        for k, v in user_data.items():
            if k.startswith("associacao_repo_"):
                idx = k.split("_")[-1]
                espaco = user_data.get(f"associacao_espaco_{idx}")
                repo = v
                if not espaco or not repo:
                    continue
                if repo in repos_vistos or espaco in espacos_vistos:
                    raise ValueError("Cada repositório deve estar associado a um espaço Confluence único. Por favor, preencha novamente.")
                repos_vistos.add(repo)
                espacos_vistos.add(espaco)
                associacoes.append({"repo": repo, "espaco": espaco})
        
        if not associacoes:
            raise ValueError("Nenhuma associação de repositório a espaço foi encontrada. Por favor, preencha novamente.")
            
        run = self.atualizar_mapeamento_espacos(run, associacoes)
        return run, associacoes


    def atualizar_mapeamento_espacos(self, run: PipelineRun, associacoes: list[dict[str, str]]) -> PipelineRun:
        try:
            for associacao in associacoes:
                for mapeamento in run.espacos_confluence.repositorios_mapeados:
                    if mapeamento.bitbucket_repo == associacao["repo"]:
                        raise ValueError(f"Repositório {associacao['repo']} já está mapeado para o espaço {mapeamento.chave_espaco}")
                    if mapeamento.chave_espaco == associacao["espaco"]:
                        raise ValueError(f"Espaço {associacao['espaco']} já está mapeado para o repositório {mapeamento.bitbucket_repo}")
                
                pagina_mapeamento_url = criar_pagina_mapeamento_servicos(self.confluence, self.settings, associacao["espaco"])
                mapeamento = MapeamentoEspacoRepositorio(
                    chave_espaco=associacao["espaco"],
                    url_espaco=f"{self.settings.atlassian_base_url}/wiki/spaces/{associacao['espaco']}",
                    bitbucket_repo=associacao["repo"],
                    url_bitbucket_repo=f"https://bitbucket.org/{self.settings.bitbucket_workspace}/{associacao['repo']}",
                    pagina_mapeamento_servicos=pagina_mapeamento_url,
                    notas="Mapeamento adicionado pelo usuário durante pipeline",
                )
                adicionar_mapeamento_espaco(
                    self.confluence,
                    self.settings,
                    mapeamento,
                )
                run.espacos_confluence.repositorios_mapeados.append(mapeamento)
                run.espacos_confluence.repositorios_nao_mapeados.remove(associacao["repo"])
                chave_espaco = associacao["espaco"]
                run.espacos_confluence.espacos_nao_mapeados = [
                    espaco
                    for espaco in run.espacos_confluence.espacos_nao_mapeados
                    if espaco.get("key") != chave_espaco
                ]
            return self.run_store.save(run)
        except Exception as exc:
            run.status = PipelineStatus.FAILED
            run = self.run_store.save(run)
            raise ValueError(f"Erro ao atualizar mapeamento de espaços: {exc}") from exc


    # ====== 3. CRIAR ESPAÇOS ======

    async def handle_criar_espacos(self, run: PipelineRun, conversation_manager: ConversationManager, 
                                   turn_context: TurnContext, user_data: dict[str, Any]) -> None:  

        requests_criacao = await self.validar_criacao_espacos(run, turn_context, conversation_manager, user_data)
        if not requests_criacao:
            return
        
        await turn_context.send_activity("Criando espaços no Confluence...")
        try:
            run = criar_espacos(
                self.confluence,
                self.settings,
                run,
                requests_criacao,
            )
            run = self.run_store.save(run)
            await turn_context.send_activity("Espaços criados com sucesso.")
        except ValueError as exc:
            logger.exception("Erro ao criar espaços (execução %s)", run.run_id)
            await turn_context.send_activity(f"Erro ao criar espaços: {exc}")
            return

        if not run.espacos_confluence.repositorios_mapeados:
            await turn_context.send_activity("Não há repositórios mapeados. Crie um novo espaço ou associe um espaço existente a um repositório.")
            construir_card_prompt_criacao_ou_associacao(run)
            await conversation_manager.send_card(turn_context, run)
            return
        
        await turn_context.send_activity("Listando espaços para seleção...")
        construir_card_selecao_espacos(run)
        await conversation_manager.send_card(turn_context, run)
        return


    async def validar_criacao_espacos(self, run: PipelineRun, turn_context: TurnContext, 
                               conversation_manager: ConversationManager, 
                               user_data: dict[str, Any]) -> bool:
        requests_criacao: list[RequestCriacaoEspaco] = []
        repos_vistos = set()
        erro_validacao = False

        idx_list = []
        for k in user_data.keys():
            if k.startswith("novo_espaco_repo_"):
                idx = k.split("_")[-1]
                idx_list.append(idx)
        
        for idx in idx_list:
            repo = user_data.get(f"novo_espaco_repo_{idx}")
            if not repo:
                continue
            if repo in repos_vistos:
                erro_validacao = True
                break
            repos_vistos.add(repo)
            payload = {
                "novo_espaco_repo": repo,
                "novo_espaco_titulo": user_data.get(f"novo_espaco_titulo_{idx}"),
                "novo_espaco_descricao": user_data.get(f"novo_espaco_descricao_{idx}", ""),
                "novo_espaco_chave": user_data.get(f"novo_espaco_chave_{idx}")
            }
            requests_criacao.append(RequestCriacaoEspaco.from_payload(payload))

        if erro_validacao:
            await turn_context.send_activity("Erro de validação: Há repositórios duplicados. Selecione um repositório por espaço.")
            construir_card_requests_criacao_espacos(run)
            await conversation_manager.send_card(turn_context, run)
            return None

        if not requests_criacao:
            await turn_context.send_activity("Nenhuma requisição de criação de espaço foi encontrada. Por favor, preencha novamente.")
            construir_card_requests_criacao_espacos(run)
            await conversation_manager.send_card(turn_context, run)
            return None
        
        return requests_criacao


    # ====== 4. SELECIONAR ESPAÇOS ======

    async def handle_selecionar_espacos(self, run: PipelineRun, conversation_manager: ConversationManager, 
                                        turn_context: TurnContext, user_data: dict[str, Any]) -> None:
        selecionados: list[str] = []
        for value in as_list(user_data.get("selecionados")):
            selecionados.append(value)
        try:
            for espaco_chave in selecionados:
                for mapeamento in run.espacos_confluence.repositorios_mapeados:
                    if mapeamento.chave_espaco == espaco_chave and mapeamento not in run.espacos_confluence.espacos_selecionados:
                        run.espacos_confluence.espacos_selecionados.append(mapeamento)
                        
            run = self.run_store.save(run)
        except ValueError as exc:
            run.status = PipelineStatus.FAILED
            run = self.run_store.save(run)
            logger.exception("Erro ao selecionar espaços (execução %s)", run.run_id)
            await turn_context.send_activity(f"Erro ao selecionar espaços: {exc}")
            return

        espacos_selecionados = [espaco.url_espaco for espaco in run.espacos_confluence.espacos_selecionados]
        await turn_context.send_activity(formatar_mensagem("Espaços selecionados com sucesso:", espacos_selecionados))

        await self.send_card_servicos(run, conversation_manager, turn_context)
        return


    async def send_card_servicos(self, run: PipelineRun, conversation_manager: ConversationManager,
                                 turn_context: TurnContext) -> None:
        try:
            await turn_context.send_activity("Listando serviços...")
            run = self.listar_servicos(run=run)
            if not run.servicos_confluence:
                await turn_context.send_activity("Não há serviços conhecidos para os espaços selecionados. Crie novas páginas de serviços.")
                construir_card_requests_criacao_servicos(run)
            else:
                construir_card_prompt_criacao_servicos(run)

            await conversation_manager.send_card(turn_context, run)
            return
        except ValueError as exc:
            logger.exception("Erro ao listar serviços (execução %s)", run.run_id)
            await turn_context.send_activity(f"Erro ao listar serviços: {exc}")
            return

    def listar_servicos(self, run: PipelineRun) -> PipelineRun:
        try:
            run.servicos_confluence = listar_servicos(
                confluence=self.confluence,
                settings=self.settings,
                mapeamentos_selecionados=run.espacos_confluence.espacos_selecionados,
            )
            run.status = PipelineStatus.AWAITING_SERVICE_SELECTION
            return self.run_store.save(run)
        except Exception as exc:
            run.status = PipelineStatus.FAILED
            run = self.run_store.save(run)
            raise ValueError(f"Erro ao listar páginas Confluence: {exc}") from exc


    # ====== 5. CRIAR SERVIÇOS ======

    async def handle_criar_servicos(self, run: PipelineRun, conversation_manager: ConversationManager, 
                                   turn_context: TurnContext, user_data: dict[str, Any]) -> None:
        requests_criacao = parse_requests_criacao_servicos(user_data)
        if not requests_criacao:
            await turn_context.send_activity("Nenhuma requisição de criação de serviço foi encontrada. Por favor, preencha novamente.")
            construir_card_requests_criacao_servicos(run)
            await conversation_manager.send_card(turn_context, run)
            return

        erro_validacao = validar_requests_servicos(requests_criacao, run.servicos_confluence)
        if erro_validacao:
            await turn_context.send_activity(f"Erro de validação: {erro_validacao}")
            construir_card_requests_criacao_servicos(run)
            await conversation_manager.send_card(turn_context, run)
            return

        await turn_context.send_activity("Criando páginas de serviços no Confluence...")
        try:
            criar_servicos_confluence(self.confluence, self.settings, requests_criacao)
            run = self.listar_servicos(run)
            await turn_context.send_activity(formatar_mensagem(
                "Serviços criados com sucesso:",
                [f"- {request.titulo} ({request.chave_espaco})" for request in requests_criacao],
            ))
        except ValueError as exc:
            run.status = PipelineStatus.FAILED
            run = self.run_store.save(run)
            logger.exception("Erro ao criar páginas de serviços (execução %s)", run.run_id)
            await turn_context.send_activity(f"Erro ao criar serviços: {exc}")
            return

        construir_card_prompt_criacao_paginas(run)
        await conversation_manager.send_card(turn_context, run)
        return


    # ====== 6. CRIAR PÁGINAS ======

    async def handle_criar_paginas(self, run: PipelineRun, conversation_manager: ConversationManager, 
                                   turn_context: TurnContext, user_data: dict[str, Any]) -> None:
        requests_criacao = parse_requests_criacao_paginas(user_data, run.servicos_confluence)
        if not requests_criacao:
            await turn_context.send_activity("Nenhuma requisição de criação de página foi encontrada. Por favor, preencha novamente.")
            construir_card_requests_criacao_paginas(run)
            await conversation_manager.send_card(turn_context, run)
            return

        erro_validacao = validar_requests_paginas(requests_criacao, run.servicos_confluence)
        if erro_validacao:
            await turn_context.send_activity(f"Erro de validação: {erro_validacao}")
            construir_card_requests_criacao_paginas(run)
            await conversation_manager.send_card(turn_context, run)
            return

        await turn_context.send_activity("Criando páginas de documentação no Confluence...")
        try:
            created_ids = criar_paginas_documentacao(self.confluence, self.settings, requests_criacao)
            run.metadata.setdefault("ids_paginas_criadas", []).extend(created_ids)
            self.listar_servicos(run)
            await turn_context.send_activity(formatar_mensagem(
                "Páginas criadas com sucesso:",
                [f"- {request.titulo} ({request.chave_espaco})" for request in requests_criacao],
            ))
        except ValueError as exc:
            run.status = PipelineStatus.FAILED
            run = self.run_store.save(run)
            logger.exception("Erro ao criar páginas (execução %s)", run.run_id)
            await turn_context.send_activity(f"Erro ao criar páginas: {exc}")
            return

        construir_card_selecao_paginas(run)
        await conversation_manager.send_card(turn_context, run)
        return


    # ====== 7. LISTAR PÁGINAS NÃO MAPEADAS ======

    async def handle_enviar_inputs_associacao_paginas(self, run: PipelineRun, conversation_manager: ConversationManager, 
                                   turn_context: TurnContext) -> None:
        try:
            run = self.listar_paginas_nao_mapeadas(run)
        except ValueError as exc:
            logger.exception("Erro ao listar páginas (execução %s)", run.run_id)
            await turn_context.send_activity(f"Erro ao listar páginas: {exc}")
            return

        paginas = run.metadata.get("paginas_nao_mapeadas") or []
        if not paginas:
            await turn_context.send_activity("Não há páginas não mapeadas nos espaços selecionados.")
            construir_card_selecao_paginas(run)
            await conversation_manager.send_card(turn_context, run)
            return

        construir_card_associacao_paginas(run, paginas)
        await conversation_manager.send_card(turn_context, run)
        return


    def listar_paginas_nao_mapeadas(self, run: PipelineRun) -> PipelineRun:
        try:
            chave_espacos = [espaco.chave_espaco for espaco in run.espacos_confluence.espacos_selecionados]
            run.metadata["paginas_nao_mapeadas"] = listar_paginas_nao_mapeadas(
                confluence=self.confluence,
                chave_espacos=chave_espacos,
                servicos=run.servicos_confluence,
            )
            return self.run_store.save(run)
        except Exception as exc:
            run.status = PipelineStatus.FAILED
            run = self.run_store.save(run)
            raise ValueError(f"Erro ao listar páginas não mapeadas: {exc}") from exc


    # ====== 8. ATUALIZAR MAPEAMENTO DE ESPAÇOS ======

    async def handle_associar_paginas_a_servicos(self, run: PipelineRun, conversation_manager: ConversationManager, 
                                                turn_context: TurnContext, user_data: dict[str, Any]) -> None:
        associacoes = parse_associacoes_paginas(user_data)
        if not associacoes:
            await turn_context.send_activity("Nenhuma associação de página a serviço foi encontrada. Por favor, preencha novamente.")
            paginas = run.metadata.get("paginas_nao_mapeadas") or []
            construir_card_associacao_paginas(run, paginas)
            await conversation_manager.send_card(turn_context, run)
            return

        paginas = run.metadata.get("paginas_nao_mapeadas") or []
        erro_validacao = validar_associacoes_paginas(associacoes, run.servicos_confluence, paginas)
        if erro_validacao:
            await turn_context.send_activity(f"Erro de validação: {erro_validacao}")
            construir_card_associacao_paginas(run, paginas)
            await conversation_manager.send_card(turn_context, run)
            return

        paginas_por_id = {pagina["id"]: pagina for pagina in paginas}
        servicos_por_id = {servico.id_servico: servico for servico in run.servicos_confluence}
        associacoes_payload = []
        for associacao in associacoes:
            pagina = paginas_por_id[associacao["id_pagina"]]
            servico = servicos_por_id[associacao["id_servico"]]
            associacoes_payload.append(
                {
                    "id_pagina": associacao["id_pagina"],
                    "id_servico": associacao["id_servico"],
                    "chave_espaco": servico.chave_espaco,
                    "descricao": pagina["title"],
                }
            )

        await turn_context.send_activity("Atualizando associações de páginas...")
        try:
            run = self.associar_paginas_a_servicos(run, associacoes_payload)
            await turn_context.send_activity("Associações de páginas atualizadas com sucesso.")
        except ValueError as exc:
            logger.exception("Erro ao associar páginas (execução %s)", run.run_id)
            await turn_context.send_activity(f"Erro ao associar páginas: {exc}")
            return

        construir_card_selecao_paginas(run)
        await conversation_manager.send_card(turn_context, run)
        return


    def associar_paginas_a_servicos(self, run: PipelineRun, associacoes: list[dict[str, str]]) -> PipelineRun:
        try:
            associar_paginas_existentes(self.confluence, self.settings, associacoes)
            return self.listar_servicos(run)
        except Exception as exc:
            run.status = PipelineStatus.FAILED
            run = self.run_store.save(run)
            raise ValueError(f"Erro ao associar páginas a serviços: {exc}") from exc
        

    # ====== 9. SELECIONAR PÁGINAS ======

    async def handle_selecionar_paginas(self, run: PipelineRun, conversation_manager: ConversationManager, 
                                        turn_context: TurnContext, user_data: dict[str, Any], email: str) -> None:
        ids_paginas = as_list(user_data.get("ids_paginas"))
        if not ids_paginas:
            await turn_context.send_activity("Selecione ao menos uma página para gerar rascunhos.")
            construir_card_selecao_paginas(run)
            await conversation_manager.send_card(turn_context, run)
            return

        await turn_context.send_activity("Gerando rascunhos de documentação...")
        try:
            run = self.gerar_rascunhos(run, ids_paginas, email)
            await turn_context.send_activity("Rascunhos gerados. Revise e aprove.")
            construir_card_revisao_rascunhos(run)
            await conversation_manager.send_card(turn_context, run)
        except ValueError as exc:
            logger.exception("Erro ao gerar rascunhos (execução %s)", run.run_id)
            await turn_context.send_activity(f"Erro ao gerar rascunhos: {exc}")


    def gerar_rascunhos(self, run: PipelineRun, ids_paginas: list[str], email: str) -> PipelineRun:
        try:
            run.status = PipelineStatus.GENERATING
            run.ids_paginas_selecionadas = ids_paginas
            ids_paginas_criadas = set(run.metadata.get("ids_paginas_criadas") or [])
            run.ids_paginas_rascunho = criar_rascunhos(
                confluence=self.confluence,
                settings=self.settings,
                run=run,
                ids_paginas=ids_paginas,
                generator=self.generator,
                ids_paginas_criadas=ids_paginas_criadas,
                email=email,
            )
            run.status = PipelineStatus.AWAITING_APPROVAL
            return self.run_store.save(run)
        except Exception as exc:
            run.status = PipelineStatus.FAILED
            run = self.run_store.save(run)
            raise ValueError(f"Erro ao gerar rascunhos: {exc}") from exc


    # ====== 10. APROVAR / REJEITAR RASCUNHOS ======

    def _excluir_rascunhos(self, ids: list[str]) -> tuple[list[str], list[str]]:
        """Exclui rascunhos da pipeline. Retorna (excluídos, falhas)."""
        excluidos: list[str] = []
        falhas: list[str] = []
        for draft_id in ids:
            try:
                if excluir_rascunho(self.confluence, draft_id):
                    excluidos.append(draft_id)
                else:
                    falhas.append(f"{draft_id} (não é mais um rascunho)")
            except Exception as exc:
                logger.exception("Erro ao excluir rascunho %s", draft_id)
                falhas.append(f"{draft_id} ({exc})")
        return excluidos, falhas

    async def handle_aprovar_rascunhos(self, run: PipelineRun, turn_context: TurnContext,
                                       user_data: dict[str, Any]) -> None:
        if run.status != PipelineStatus.AWAITING_APPROVAL:
            await turn_context.send_activity(f"Esta execução não está aguardando aprovação (status: {run.status.value}).")
            return
        ids = as_list(user_data.get("ids_paginas_rascunho")) or list(run.ids_paginas_rascunho)
        targets = run.metadata.get("draft_targets") or {}
        await turn_context.send_activity("Publicando documentação aprovada...")
        publicadas: list[str] = []
        rascunhos_para_excluir: list[str] = []
        try:
            for draft_id in ids:
                target = targets.get(draft_id)
                if not target:
                    continue
                id_destino = target.get("target_page_id")
                page = publicar_rascunho(
                    self.confluence,
                    id_pagina_rascunho=draft_id,
                    id_pagina_destino=id_destino,
                    titulo_final=target["final_title"],
                    body_storage=target["body_storage"],
                )
                url = page_view_url(self.settings.atlassian_base_url, page.get("id") or draft_id)
                publicadas.append(f"[{page.get('title') or target['final_title']}]({url})")
                target["publicado"] = True
                if id_destino:
                    # O conteúdo foi para a página de destino; o rascunho não é mais necessário.
                    rascunhos_para_excluir.append(draft_id)
        except Exception as exc:
            logger.exception("Erro ao publicar rascunhos da execução %s", run.run_id)
            run.status = PipelineStatus.FAILED
            self.run_store.save(run)
            linhas = [f"Erro ao publicar rascunhos: {exc}"]
            if publicadas:
                linhas.append("Já publicadas: " + ", ".join(publicadas))
            await turn_context.send_activity(formatar_mensagem("Falha na publicação", linhas))
            return

        if not publicadas:
            await turn_context.send_activity("Nenhum rascunho válido selecionado.")
            return

        # Rascunhos não selecionados são tratados como rejeitados.
        nao_selecionados = [d for d in run.ids_paginas_rascunho if d not in ids]
        excluidos, falhas = self._excluir_rascunhos(rascunhos_para_excluir + nao_selecionados)

        run.status = PipelineStatus.PUBLISHED
        run.metadata["paginas_publicadas"] = publicadas
        run.metadata["rascunhos_excluidos"] = excluidos
        self.run_store.save(run)
        linhas = list(publicadas)
        if excluidos:
            linhas.append(f"Rascunhos excluídos: {len(excluidos)}")
        if falhas:
            linhas.append("Não foi possível excluir os rascunhos: " + "; ".join(falhas))
        await turn_context.send_activity(formatar_mensagem("Documentação publicada:", linhas))

        try:
            jira = JiraClient(self.settings)
            try:
                jira.adicionar_comentario(
                    run.jira_ticket.issue_key,
                    "Documentação atualizada pela pipeline: " + ", ".join(publicadas),
                )
            finally:
                jira.close()
        except Exception as exc:
            logger.exception("Erro ao comentar no Jira")
            await turn_context.send_activity(f"Não foi possível comentar no Jira: {exc}")

    async def handle_rejeitar_rascunhos(self, run: PipelineRun, turn_context: TurnContext) -> None:
        excluidos, falhas = self._excluir_rascunhos(list(run.ids_paginas_rascunho))
        run.status = PipelineStatus.CANCELLED
        run.metadata["rascunhos_excluidos"] = excluidos
        self.run_store.save(run)
        linhas = ["Nada foi publicado."]
        if excluidos:
            linhas.append(f"Rascunhos excluídos: {len(excluidos)}")
        if falhas:
            linhas.append("Não foi possível excluir os rascunhos: " + "; ".join(falhas))
        await turn_context.send_activity(formatar_mensagem("Rascunhos rejeitados.", linhas))


def serialize_run(run: PipelineRun) -> dict[str, Any]:
    return run.to_storage_dict()


__all__ = ["DocumentationPipeline", "serialize_run"]
