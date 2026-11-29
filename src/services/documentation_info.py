from __future__ import annotations
from typing import Any

import datetime
import logging
from botbuilder.core import TurnContext
from botbuilder.core.teams import TeamsInfo
from botbuilder.schema import Activity, Attachment

from teams_automation_bot.config import Settings
from clients.confluence import ConfluenceClient
from bot_cards.documentation_info import construir_card_selecionar_servico
from documentation_pipeline.confluence.confluence_service import (
    carregar_paginas_com_llamaindex,
    query_about_service,
    listar_todos_servicos,
)
from documentation_pipeline.confluence.mapeamentos_confluence import get_servico_by_id
from persistence.sqlite import get_conversation_store
from teams_automation_bot.email_alias import resolve_email_alias


logger = logging.getLogger(__name__)


async def send_documentation_info_card(turn_context: TurnContext, settings: Settings):
    confluence = ConfluenceClient(settings)
    try:
        servicos = listar_todos_servicos(
            confluence_client=confluence,
            settings=settings,
        )
    except Exception as exc:
        logger.exception("Erro ao listar serviços: %s", exc)
        await turn_context.send_activity(f"Não foi possível listar os serviços: {exc}")
        return
    finally:
        confluence.close()

    if not servicos:
        await turn_context.send_activity("Nenhum serviço cadastrado foi encontrado.")
        return

    card = construir_card_selecionar_servico(servicos)
    card_attachment = Attachment(
        content_type="application/vnd.microsoft.card.adaptive",
        content=card,
    )
    activity = Activity(
        type="message",
        attachments=[card_attachment],
    )
    await turn_context.send_activity(activity)
    return


async def _teams_user_email(turn_context: TurnContext) -> str | None:
    try:
        member = await TeamsInfo.get_member(turn_context, turn_context.activity.from_property.id)
        return resolve_email_alias((member.email or member.user_principal_name or "").lower() or None)
    except Exception:
        return None


async def get_documentation_info(user_data: dict[str, Any],
                                 turn_context: TurnContext, settings: Settings,
                                 email: str | None = None):
    servico_escolhido = str(user_data.get("servico_escolhido") or "").strip()
    if not servico_escolhido or "//" not in servico_escolhido:
        await turn_context.send_activity("Selecione um serviço válido antes de confirmar.")
        return

    id_servico, chave_espaco = servico_escolhido.split("//", 1)
    email = email or await _teams_user_email(turn_context)
    store = get_conversation_store()
    current_month = datetime.date.today().strftime("%Y-%m")

    if email:
        usage = store.check_threshold(email, current_month, settings.max_token_usage_per_month)
        if usage["exceeded"]:
            await turn_context.send_activity("Limite de uso de tokens atingido para este mês.")
            return

    confluence = ConfluenceClient(settings)
    try:
        servico = get_servico_by_id(confluence, settings, id_servico, chave_espaco)
        page_ids = [pag.id_pagina for pag in servico.paginas_documentacao if pag.id_pagina]
        if not page_ids:
            await turn_context.send_activity(
                f"O serviço {servico.titulo} ({chave_espaco}) não possui páginas de documentação associadas."
            )
            return

        await turn_context.send_activity(
            f"Carregando documentação de {servico.titulo} ({len(page_ids)} página(s))..."
        )
        docs = carregar_paginas_com_llamaindex(settings, page_ids)
        result = query_about_service(
            settings,
            docs,
            user_data.get("prompt_info_servico"),
        )
        if email and (result.prompt_tokens or result.completion_tokens):
            store.record_token_usage(email, result.prompt_tokens, result.completion_tokens)
        await turn_context.send_activity(result.text)
        return
    except Exception as exc:
        logger.exception("Erro ao consultar serviço: %s", exc)
        await turn_context.send_activity(f"Não foi possível responder sobre o serviço: {exc}")
        return
    finally:
        confluence.close()
