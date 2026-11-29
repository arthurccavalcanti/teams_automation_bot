import asyncio
from types import SimpleNamespace

import pytest

from teams_automation_bot.config import get_settings
import teams_automation_bot.conversation_manager as cm
import teams_automation_bot.email_alias as email_alias
from teams_automation_bot.email_alias import resolve_email_alias
from parsers.jira_parser import validate_jira_webook_payload
from persistence.sqlite import SQLiteConversationStore

TEAMS = "teams-user@example.com"
OUTLOOK = "aliased-user@example.com"


@pytest.fixture(autouse=True)
def _alias_map(monkeypatch):
    monkeypatch.setenv("ENABLE_EMAIL_ALIAS", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(email_alias, "EMAIL_ALIASES", {TEAMS: OUTLOOK})
    yield
    get_settings.cache_clear()


def test_alias_disabled_by_default(monkeypatch):
    monkeypatch.setenv("ENABLE_EMAIL_ALIAS", "false")
    get_settings.cache_clear()
    assert resolve_email_alias(TEAMS) == TEAMS


def test_alias_case_insensitive():
    assert resolve_email_alias(TEAMS) == OUTLOOK
    assert resolve_email_alias("  Teams-User@Example.com ") == OUTLOOK


def test_non_aliased_emails_pass_through_lowercased():
    assert resolve_email_alias("Someone@Example.com") == "someone@example.com"
    assert resolve_email_alias(None) is None
    assert resolve_email_alias("") == ""


def test_alias_log_does_not_contain_emails(caplog):
    caplog.set_level("INFO")
    resolve_email_alias(TEAMS)
    assert "Alias de email aplicado" in caplog.text
    assert TEAMS not in caplog.text and OUTLOOK not in caplog.text


class _Ctx:
    def __init__(self):
        self.activity = SimpleNamespace(from_property=SimpleNamespace(id="29:user"))
        self.sent = []

    async def send_activity(self, message):
        self.sent.append(message)


def _manager_with_teams_member(monkeypatch, email):
    async def get_member(turn_context, member_id):
        return SimpleNamespace(email=email, user_principal_name=email)
    monkeypatch.setattr(cm.TeamsInfo, "get_member", staticmethod(get_member))
    return cm.ConversationManager.__new__(cm.ConversationManager)


def test_get_member_email_applies_alias(monkeypatch):
    manager = _manager_with_teams_member(monkeypatch, "Teams-User@Example.com")
    assert asyncio.run(manager.get_member_email(_Ctx())) == OUTLOOK


def test_option_1_subscribes_outlook_address(monkeypatch):
    from botbuilder.schema import ChannelAccount, ConversationAccount, ConversationReference
    store = SQLiteConversationStore(in_memory=True)
    monkeypatch.setattr(cm, "conversation_store", store)
    monkeypatch.setattr(cm.TurnContext, "get_conversation_reference", staticmethod(
        lambda activity: ConversationReference(user=ChannelAccount(id="29:user"),
                                               conversation=ConversationAccount(id="a:conv"))))
    manager = _manager_with_teams_member(monkeypatch, TEAMS)
    asyncio.run(manager.handle_keyword(_Ctx(), "1"))
    assert store.is_cadastrado_pipeline(email=OUTLOOK) is True
    assert store.is_cadastrado_pipeline(email=TEAMS) is False


def test_jira_webhook_emails_are_aliased():
    ticket = validate_jira_webook_payload({
        "issue_key": "SCRUM-5", "issue_id": "1", "issue_url": "https://x/browse/SCRUM-5",
        "assignee_email": TEAMS, "reporter_email": OUTLOOK, "pullRequests": [],
    })
    assert ticket.assignee_email == OUTLOOK
    assert ticket.reporter_email == OUTLOOK
