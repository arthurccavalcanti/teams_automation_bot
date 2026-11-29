"""Alias fixo de email do Teams -> email usado no Atlassian/Bitbucket.

Usado apenas para debug ou testes locais.
Permite que usuário vinculado a conta do Teams possa acessar outras contas na Atlassian.
"""
from __future__ import annotations

import logging

from teams_automation_bot.config import get_settings

logger = logging.getLogger(__name__)

EMAIL_ALIASES: dict[str, str] = {
    "original@mail.com": "alias@email.com",
}


def resolve_email_alias(email: str | None) -> str | None:
    if not email:
        return email
    key = email.strip().lower()
    if not get_settings().enable_email_alias:
        return key
    alias = EMAIL_ALIASES.get(key)
    if alias:
        logger.info("Alias de email aplicado ao usuário do Teams")
        return alias
    return key
