from __future__ import annotations

import logging
import pprint

import uvicorn
from fastapi import FastAPI

from teams_automation_bot.config import get_settings
from teams_automation_bot.endpoints import router as endpoints


settings = get_settings()
logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)
VERSION = "0.1.0"


def create_app() -> FastAPI:
    fast_api_app = FastAPI(
        title="Teams Automation Bot",
        version=VERSION
    )
    fast_api_app.include_router(endpoints)

    return fast_api_app

app = create_app()

def run() -> None:
    uvicorn.run(
        "teams_automation_bot.app:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=False,
    )


if __name__ == "__main__":
    run()
    logger.info("Aplicação iniciou com configurações: %s", pprint.pformat(settings))
