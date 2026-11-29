from __future__ import annotations

import logging

from botbuilder.core import ActivityHandler, TurnContext, BotFrameworkAdapter
from botbuilder.core.teams import TeamsInfo

from teams_automation_bot.config import Settings
from teams_automation_bot.conversation_manager import ConversationManager
from teams_automation_bot.email_alias import resolve_email_alias
from teams_automation_bot.background import agendar
from teams_automation_bot.pipeline_guard import (
    acao_permitida,
    run_locks,
)

from persistence.sqlite import conversation_store


logger = logging.getLogger(__name__)

KEYWORDS = ["1", "2", "3", "4", "5"]
PIPELINE_ACTIONS = [
    "cancelar",
    "listar_espacos",
    "enviar_inputs_associacao_espacos",
    "associar_espacos_repositorios",
    "enviar_selecao_espacos",
    "enviar_inputs_criacao_espacos",
    "criar_espacos",
    "selecionar_espacos",
    "enviar_inputs_criacao_servicos",
    "criar_servicos",
    "enviar_prompt_criacao_paginas",
    "enviar_inputs_criacao_paginas",
    "criar_paginas",
    "enviar_inputs_associacao_paginas",
    "associar_paginas_a_servicos",
    "enviar_selecao_paginas",
    "selecionar_paginas",
    "gerar_rascunhos",
    "aprovar_rascunhos",
    "rejeitar_rascunhos",
]
MENSAGEM_PROCESSANDO = "Processando…"
MENU_TEXT = "\n\n".join([
    "**Olá, em que posso te ajudar?**",
    "1. Digite '1' para receber notificações da pipeline.",
    "2. Digite '2' para parar de receber notificações da pipeline.",
    "3. Digite '3' para obter informações sobre um serviço.",
    "4. Digite '4' para listar seus tickets ativos no Jira.",
    "5. Digite '5' para listar seus Pull Requests abertos no Bitbucket.",
])
SERVICO_ACTIONS = [
    "confirmar_selecao_servico",
    "cancelar_selecao_servico"
]


class TeamsBot(ActivityHandler):

    def __init__(self, settings: Settings, adapter: BotFrameworkAdapter) -> None:
        self.settings = settings
        self.adapter = adapter
        

    async def on_members_added_activity(self, members_added, turn_context: TurnContext):
        for member in members_added:
            # Se o membro não for o  próprio bot, salva a referência da conversa
            if member.id != turn_context.activity.recipient.id:      
                member_info = await TeamsInfo.get_member(turn_context, turn_context.activity.from_property.id)
                if not member_info or not member_info.email:
                    await turn_context.send_activity(
                        "Houve um erro ao cadastrar o seu email no bot.\n\n"
                        "Sem o seu email, o bot não consegue iniciar conversas para enviar notificações.\n\n"
                        "Tente adicionar o bot ao chat novamente."
                    )
                    continue
                reference = TurnContext.get_conversation_reference(turn_context.activity)
                email = resolve_email_alias(member_info.email)
                conversation_store.save_reference(email, member_info.user_principal_name or email, reference, True)
                
                logger.info("Bot cadastrado com sucesso para email: %s", email)
                await turn_context.send_activity(
                    f"Olá {member_info.display_name}! O bot foi cadastrado com sucesso para o email {email}.\n\n"
                    "Você já está cadastrado para receber notificações da pipeline.\n\n"
                    "Para mais informações, me chame no chat."
                )


    # === AO RECEBER UMA MENSAGEM ===
    async def on_message_activity(self, turn_context: TurnContext) -> None:

        conversation_manager = ConversationManager()

        # === AÇÕES DE CARDS ===
        user_data = turn_context.activity.value
        if user_data:
            action = str(user_data.get("action") or "")
            run_id = str(user_data.get("run_id") or "")

            if action in PIPELINE_ACTIONS:
                if not run_id:
                    await turn_context.send_activity(
                        "Ocorreu um erro ao carregar a ação da pipeline. Tente novamente mais tarde."
                    )
                    return 

                await self._agendar_acao_pipeline(conversation_manager, user_data, turn_context, action, run_id)
                return
            
            if action in SERVICO_ACTIONS:
                if action == "confirmar_selecao_servico":
                    await conversation_manager.capture_member_email(turn_context)
                    await turn_context.send_activity(MENSAGEM_PROCESSANDO)
                    agendar(
                        self.adapter, self.settings.microsoft_app_id,
                        TurnContext.get_conversation_reference(turn_context.activity),
                        lambda ctx: conversation_manager.handle_servico_info(user_data, ctx),
                        descricao="a consulta sobre o serviço",
                        channel_data=getattr(turn_context.activity, "channel_data", None),
                    )
                    return
                await conversation_manager.handle_servico_info(user_data, turn_context)
                return

                
        # === MENSAGENS DE TEXTO ===
        user_message = turn_context.activity.text.strip().lower() if turn_context.activity.text else ""
        if user_message in KEYWORDS:
            await conversation_manager.handle_keyword(turn_context, user_message)
            return
            
        await turn_context.send_activity(MENU_TEXT)


    async def _agendar_acao_pipeline(self, conversation_manager: ConversationManager, user_data: dict,
                                     turn_context: TurnContext, action: str, run_id: str) -> None:
        """Valida a ação contra o status da execução e processa em segundo plano."""
        run = conversation_manager.pipeline.run_store.get(run_id)
        if not run:
            await turn_context.send_activity(f"Execução {run_id} não encontrada. Ela pode ter expirado.")
            return

        if not acao_permitida(action, run.status):
            logger.warning("Ação %s ignorada: execução %s está em %s", action, run_id, run.status.value)
            return

        if not run_locks.try_acquire(run_id):
            logger.warning("Ação %s ignorada: execução %s já está em processamento", action, run_id)
            return

        try:
            # Obtém channel data e email da mensagem inicial
            await conversation_manager.capture_member_email(turn_context)
            await turn_context.send_activity(MENSAGEM_PROCESSANDO)
            agendar(
                self.adapter, self.settings.microsoft_app_id,
                TurnContext.get_conversation_reference(turn_context.activity),
                lambda ctx: conversation_manager.handle_pipeline(user_data, ctx),
                descricao="a ação da pipeline",
                on_finally=lambda: run_locks.release(run_id),
                channel_data=getattr(turn_context.activity, "channel_data", None),
            )
        except Exception:
            run_locks.release(run_id)
            raise
