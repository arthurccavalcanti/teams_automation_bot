import asyncio

from botbuilder.schema import Activity

import teams_automation_bot.conversation_manager as cm
from persistence.sqlite import SQLiteConversationStore

TEAMS_EMAIL = "teams-user@example.com"
_SERVICE_URL = "https://smba.trafficmanager.net/amer/00000000-0000-0000-0000-000000000000/"


def _teams_activity(activity_id: str, text: str) -> Activity:
    """Atividade do Teams (personal chat); cada mensagem tem id/timestamp próprios."""
    return Activity().deserialize({
        "type": "message", "id": activity_id, "text": text, "textFormat": "plain",
        "timestamp": f"2026-11-18T19:10:{int(activity_id) % 60:02d}.000Z",
        "channelId": "msteams", "serviceUrl": _SERVICE_URL,
        "from": {"id": "29:1155RH59KX-user", "name": "Bob",
                 "aadObjectId": "ff427e67-9092-4bf7-9e4a-0774a8cef9ed"},
        "conversation": {"conversationType": "personal", "id": "a:1nEq50qLcoMV6VQ-conv",
                         "tenantId": "cb750841-3aed-42d5-8b7c-99560c38959d"},
        "recipient": {"id": "28:85651c44-dfe6-43f4-b74f-0e5fbe732cb2", "name": "Bot Teams"},
        "channelData": {"tenant": {"id": "cb750841-3aed-42d5-8b7c-99560c38959d"}},
        "locale": "pt-BR",
    })


class _FakeTurnContext:
    def __init__(self, activity: Activity) -> None:
        self.activity = activity
        self.sent = []

    async def send_activity(self, message):
        self.sent.append(message)


def _manager(monkeypatch, store, email=TEAMS_EMAIL):
    monkeypatch.setattr(cm, "conversation_store", store)
    manager = cm.ConversationManager.__new__(cm.ConversationManager)

    async def _email(turn_context):
        return email

    monkeypatch.setattr(manager, "get_member_email", _email)
    return manager


def _send(manager, activity_id: str, text: str) -> str:
    ctx = _FakeTurnContext(_teams_activity(activity_id, text))
    asyncio.run(manager.handle_keyword(ctx, text))
    return ctx.sent[-1]


def test_subscribe_unsubscribe_across_distinct_activities(monkeypatch):
    # Usuário sem linha no banco (bot instalado antes deste banco existir).
    store = SQLiteConversationStore(in_memory=True)
    manager = _manager(monkeypatch, store)

    assert "foi cadastrado" in _send(manager, "1795029041901", "1")
    assert store.is_cadastrado_pipeline(email=TEAMS_EMAIL) is True
    assert "já está cadastrado" in _send(manager, "1795029041902", "1")
    assert "foi descadastrado" in _send(manager, "1795029047403", "2")
    assert store.is_cadastrado_pipeline(email=TEAMS_EMAIL) is False
    assert "já está descadastrado" in _send(manager, "1795029057904", "2")
    assert "foi cadastrado" in _send(manager, "1795029065005", "1")
    # O webhook encontra o usuário pelo email e há uma referência para a conversa proativa.
    assert store.get_reference(TEAMS_EMAIL) is not None


def test_existing_subscription_from_install_is_respected(monkeypatch):
    store = SQLiteConversationStore(in_memory=True)
    from botbuilder.core import TurnContext
    install_ref = TurnContext.get_conversation_reference(_teams_activity("1795020000000", ""))
    store.save_reference(TEAMS_EMAIL, TEAMS_EMAIL, install_ref, True)  # on_members_added
    manager = _manager(monkeypatch, store)

    assert "foi descadastrado" in _send(manager, "1795029047411", "2")
    assert store.is_cadastrado_pipeline(email=TEAMS_EMAIL) is False


def test_option_1_without_teams_email(monkeypatch):
    store = SQLiteConversationStore(in_memory=True)
    manager = _manager(monkeypatch, store, email=None)
    assert "Não foi possível identificar seu email" in _send(manager, "1795029041999", "1")


def test_option_3_does_not_fall_through_to_invalid_option(monkeypatch):
    store = SQLiteConversationStore(in_memory=True)
    manager = _manager(monkeypatch, store)
    manager.settings = None
    calls = []

    async def _fake_card(turn_context, settings):
        calls.append(True)
        await turn_context.send_activity("CARD")

    monkeypatch.setattr(cm, "send_documentation_info_card", _fake_card)
    ctx = _FakeTurnContext(_teams_activity("1795029091967", "3"))
    asyncio.run(manager.handle_keyword(ctx, "3"))
    assert calls == [True]
    assert ctx.sent == ["Listando serviços...", "CARD"]
    assert "Opção inválida." not in ctx.sent
