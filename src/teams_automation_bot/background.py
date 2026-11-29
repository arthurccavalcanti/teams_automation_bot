"""Processamento de ações de card fora do request do Teams ("ack-fast").

O Teams mostra "Something went wrong. Please try again." quando a resposta HTTP a um
Action.Submit demora (alguns segundos), mesmo que o bot termine depois sem erro. 

Por isso o bot responde logo, devolve o HTTP e continua o trabalho numa task asyncio,
enviando os resultados pela ConversationReference (continue_conversation).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

from botbuilder.core import BotAdapter, TurnContext
from botbuilder.schema import ConversationReference
from botframework.connector.auth import ClaimsIdentity

logger = logging.getLogger(__name__)

# Referências fortes às tasks em execução (o loop guarda só referências fracas).
_tasks: set[asyncio.Task] = set()

Handler = Callable[[TurnContext], Awaitable[None]]


def agendar(adapter: BotAdapter, app_id: str | None, reference: ConversationReference,
            handler: Handler, *, descricao: str,
            on_finally: Callable[[], None] | None = None,
            channel_data: object | None = None) -> asyncio.Task:
    task = asyncio.create_task(
        _executar(adapter, app_id, reference, handler, descricao, on_finally, channel_data)
    )
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return task


async def _executar(adapter: BotAdapter, app_id: str | None, reference: ConversationReference,
                    handler: Handler, descricao: str, on_finally: Callable[[], None] | None,
                    channel_data: object | None) -> None:
    async def callback(context: TurnContext) -> None:
        if channel_data is not None and getattr(context.activity, "channel_data", None) is None:
            # Precisa de channel_ data para TeamsInfo.getMember
            context.activity.channel_data = channel_data
        try:
            await handler(context)
        except Exception as exc:
            logger.exception("Erro em segundo plano ao processar %s", descricao)
            try:
                await context.send_activity(f"Houve um erro ao processar {descricao}: {exc}")
            except Exception:
                logger.exception("Não foi possível avisar o usuário sobre o erro em %s", descricao)

    try:
        if app_id:
            await adapter.continue_conversation(reference, callback, bot_id=app_id)
        else:
            await adapter.continue_conversation(
                reference, callback, bot_id="",
                claims_identity=ClaimsIdentity(claims={}, is_authenticated=True),
            )
    except Exception:
        logger.exception("Falha ao continuar a conversa para processar %s", descricao)
    finally:
        if on_finally:
            on_finally()


