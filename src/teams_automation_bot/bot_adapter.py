import logging

from botbuilder.core import BotFrameworkAdapter, BotFrameworkAdapterSettings

from teams_automation_bot.config import get_settings

logger = logging.getLogger(__name__)

settings =  get_settings()

def create_bot_adapter() -> BotFrameworkAdapter | None:
    adapter = BotFrameworkAdapter(
        BotFrameworkAdapterSettings(
            app_id=settings.microsoft_app_id,
            app_password=settings.microsoft_app_password,
            channel_auth_tenant=settings.microsoft_app_tenant_id,
        )
    )
    logger.info("Bot adapter criado com sucesso")
    return adapter

bot_adapter = create_bot_adapter()

def get_bot_adapter() -> BotFrameworkAdapter:
    if bot_adapter is None:
        raise ValueError("Bot adapter não configurado")
    return bot_adapter