from __future__ import annotations

from typing import Any

import logging

from botbuilder.core import TurnContext, MessageFactory
from botbuilder.core.teams import TeamsInfo
from botbuilder.schema import Activity, Attachment
from botframework.connector.auth import ClaimsIdentity

from teams_automation_bot.config import get_settings
from teams_automation_bot.bot_adapter import get_bot_adapter
from teams_automation_bot.email_alias import resolve_email_alias

from models.docs_pipeline import PipelineRun

from documentation_pipeline.pipeline import DocumentationPipeline

from bot_cards.documentation_pipeline_cards import (
    construir_card_requests_criacao_servicos,
    construir_card_prompt_criacao_paginas,
    construir_card_requests_criacao_paginas,
    construir_card_requests_criacao_espacos,
    construir_card_confirmacao_pipeline,
    construir_card_associar_espacos_repositorios,
    construir_card_selecao_espacos,
    construir_card_selecao_paginas,
)
from services.atlassian_services import get_active_jira_tickets, get_open_prs_by_account_id
from services.documentation_info import get_documentation_info, send_documentation_info_card

from persistence.sqlite import conversation_store


logger = logging.getLogger(__name__)


class ConversationManager:

    member_email: str | None = None

    def __init__(self) -> None:
        self.adapter = get_bot_adapter()
        self.settings = get_settings()
        self.pipeline = DocumentationPipeline()
        self.member_email: str | None = None


    async def start_conversation(self, run: PipelineRun) -> None:
        ticket_email = run.jira_ticket.assignee_email or run.jira_ticket.reporter_email
        if not ticket_email:
            logger.warning("Sem email para iniciar conversa na execução %s", run.run_id)
            return

        reference = conversation_store.get_reference(ticket_email)
        if not reference:
            logger.warning("Nenhuma referência do Teams encontrada para %s no banco de dados", ticket_email)
            return

        async def send_first_card(context: TurnContext):
            card = construir_card_confirmacao_pipeline(run)
            card_attachment = Attachment(
                content_type="application/vnd.microsoft.card.adaptive",
                content=card
            )
            message = MessageFactory.attachment(card_attachment)
            await context.send_activity(message)

        try:
            app_id = self.settings.microsoft_app_id

            if not app_id:
                await self.adapter.continue_conversation(
                    reference=reference,
                    callback=send_first_card,
                    bot_id="",
                    claims_identity=ClaimsIdentity(claims={}, is_authenticated=True)
                )
            else:
                await self.adapter.continue_conversation(
                    reference=reference,
                    callback=send_first_card,
                    bot_id=app_id
                )
        except Exception as e:
            logger.exception("Erro ao iniciar conversa: %s", e)


    async def send_card(self, context: TurnContext, run: PipelineRun) -> None:
        card = run.metadata.get("pending_card")
        if not card:
            logger.warning("Nenhum card pendente encontrado para a execução %s", run.run_id)
            return

        card_attachment = Attachment(
            content_type="application/vnd.microsoft.card.adaptive",
            content=card
        )
        activity = Activity(
            type="message",
            attachments=[card_attachment]
        )
        await context.send_activity(activity)


    async def capture_member_email(self, turn_context: TurnContext) -> str | None:
        """Busca o email no turno original e guarda para o processamento em segundo plano."""
        self.member_email = await self.get_member_email(turn_context)
        return self.member_email

    async def get_member_email(self, turn_context: TurnContext) -> str | None:
        if self.member_email:
            return self.member_email
        try:
            member_info = await TeamsInfo.get_member(
                turn_context, turn_context.activity.from_property.id
            )
        except Exception:
            logger.exception("Não foi possível obter o membro do Teams")
            return None
        email = member_info.email or member_info.user_principal_name
        return resolve_email_alias(email) if email else None


    async def is_admin(self, turn_context: TurnContext) -> bool:
        email = await self.get_member_email(turn_context)
        return conversation_store.is_admin(email)


    async def require_admin(self, turn_context: TurnContext) -> bool:
        if await self.is_admin(turn_context):
            return True
        await turn_context.send_activity("Apenas administradores podem criar espaços Confluence")
        return False


    async def handle_keyword(self, turn_context: TurnContext, user_message: str) -> None:
        if user_message in ("1", "2"):
            # A inscrição é identificada pelo email do Teams
            #  ConversationReference muda a cada atividade, então não pode ser usada como chave de comparação.
            email = await self.get_member_email(turn_context)
            if not email:
                await turn_context.send_activity("Não foi possível identificar seu email no Teams.")
                return
            reference = TurnContext.get_conversation_reference(turn_context.activity)
            # Garante registro do usuário e atualiza a referência usada para mensagens proativas.
            conversation_store.save_reference(email, email, reference)
            cadastrado = conversation_store.is_cadastrado_pipeline(email=email)

            if user_message == "1":
                if not cadastrado:
                    conversation_store.set_cadastrado_pipeline_por_email(email, True)
                    await turn_context.send_activity("Você foi cadastrado para receber notificações da pipeline.")
                else:
                    await turn_context.send_activity("Você já está cadastrado para receber notificações da pipeline.")
            else:
                if cadastrado:
                    conversation_store.set_cadastrado_pipeline_por_email(email, False)
                    await turn_context.send_activity("Você foi descadastrado para receber notificações da pipeline.")
                else:
                    await turn_context.send_activity("Você já está descadastrado para receber notificações da pipeline.")
            return
        
        elif user_message == "3":
            await turn_context.send_activity("Listando serviços...")
            await send_documentation_info_card(turn_context, self.settings)
            return
               
        elif user_message == "4":
            await turn_context.send_activity("Buscando seus tickets ativos no Jira...")
            email = await self.get_member_email(turn_context)
            if not email:
                await turn_context.send_activity("Não foi possível identificar seu email no Teams para buscar os tickets.")
                return
            await get_active_jira_tickets(email, turn_context, self.settings)
            return

        elif user_message == "5":
            await turn_context.send_activity("Buscando seus Pull Requests abertos no Bitbucket (isso pode levar alguns segundos)...")
            email = await self.get_member_email(turn_context)
            if not email:
                await turn_context.send_activity("Não foi possível identificar seu email no Teams.")
                return
            await get_open_prs_by_account_id(email, turn_context, self.settings)
            return

        await turn_context.send_activity("Opção inválida.")


    async def handle_pipeline(self, user_data: dict[str, Any], turn_context: TurnContext) -> None:
        action = str(user_data.get("action") or "")
        run_id = str(user_data.get("run_id") or "")

        run = self.pipeline.run_store.get(run_id)
        if not run:
            raise KeyError(f"Execução {run_id} não encontrada")

        try:
            if action == "cancelar":
                self.pipeline.cancelar(run)
                await turn_context.send_activity("Execução da pipeline cancelada com sucesso!")
                return

            if action == "listar_espacos":
                is_admin = await self.is_admin(turn_context)
                await self.pipeline.handle_listar_espacos(run, self, turn_context, is_admin)
                return

            if action == "enviar_inputs_associacao_espacos":
                construir_card_associar_espacos_repositorios(run, self.settings.bitbucket_workspace)
                await self.send_card(turn_context, run)
                return

            if action == "associar_espacos_repositorios":
                is_admin = await self.is_admin(turn_context)
                await self.pipeline.handle_associar_espacos_repositorios(
                    run, self, turn_context, user_data, is_admin
                )
                return

            if action == "enviar_selecao_espacos":
                construir_card_selecao_espacos(run)
                await self.send_card(turn_context, run)
                return

            if action == "enviar_inputs_criacao_espacos":
                if not await self.require_admin(turn_context):
                    return
                construir_card_requests_criacao_espacos(run)
                await self.send_card(turn_context, run)
                return

            if action == "criar_espacos":
                if not await self.require_admin(turn_context):
                    return
                await self.pipeline.handle_criar_espacos(run, self, turn_context, user_data)
                return

            if action == "selecionar_espacos":
                await self.pipeline.handle_selecionar_espacos(run, self, turn_context, user_data)
                return

            if action == "enviar_inputs_criacao_servicos":
                construir_card_requests_criacao_servicos(run)
                await self.send_card(turn_context, run)
                return

            if action == "criar_servicos":
                await self.pipeline.handle_criar_servicos(run, self, turn_context, user_data)
                return

            if action == "enviar_prompt_criacao_paginas":
                construir_card_prompt_criacao_paginas(run)
                await self.send_card(turn_context, run)
                return

            if action == "enviar_inputs_criacao_paginas":
                construir_card_requests_criacao_paginas(run)
                await self.send_card(turn_context, run)
                return

            if action == "criar_paginas":
                await self.pipeline.handle_criar_paginas(run, self, turn_context, user_data)
                return

            if action == "enviar_inputs_associacao_paginas":
                await self.pipeline.handle_enviar_inputs_associacao_paginas(run, self, turn_context)
                return

            if action == "associar_paginas_a_servicos":
                await self.pipeline.handle_associar_paginas_a_servicos(run, self, turn_context, user_data)
                return

            if action == "enviar_selecao_paginas":
                construir_card_selecao_paginas(run)
                await self.send_card(turn_context, run)
                return

            # O card de seleção de páginas envia "gerar_rascunhos".
            if action in ("selecionar_paginas", "gerar_rascunhos"):
                email = (await self.get_member_email(turn_context)
                         or resolve_email_alias(run.jira_ticket.assignee_email or run.jira_ticket.reporter_email or None))
                await self.pipeline.handle_selecionar_paginas(run, self, turn_context, user_data, email)
                return

            if action == "aprovar_rascunhos":
                await self.pipeline.handle_aprovar_rascunhos(run, turn_context, user_data)
                return

            if action == "rejeitar_rascunhos":
                await self.pipeline.handle_rejeitar_rascunhos(run, turn_context)
                return

            await turn_context.send_activity(f"Ação da pipeline não reconhecida: {action}")

        except Exception as exc:
            logger.exception("(conversation_manager) Erro no bot da pipeline %s", exc)
            await turn_context.send_activity(f"Houve um erro ao processar a pipeline: {exc}")
        finally:
            self.pipeline.close()


    async def handle_servico_info(self, user_data: dict[str, Any], turn_context: TurnContext) -> None:
        action = str(user_data.get("action") or "")

        if action == "cancelar_selecao_servico":
            await turn_context.send_activity("Operação cancelada")
            return

        if action == "confirmar_selecao_servico":
            await get_documentation_info(user_data, turn_context, self.settings, email=self.member_email)
            return
        
        await turn_context.send_activity("Opção inválida.")
        return
