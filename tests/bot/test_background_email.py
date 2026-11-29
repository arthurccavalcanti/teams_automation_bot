import asyncio
from types import SimpleNamespace

import pytest

from teams_automation_bot.config import get_settings
import teams_automation_bot.conversation_manager as cm
import teams_automation_bot.email_alias as email_alias
from bot_cards import documentation_pipeline_cards as cards
from teams_automation_bot import background
from models.bitbucket import MergedPullRequest
from models.confluence import InfoPaginaDocumentacao, InfoServico
from models.docs_pipeline import PipelineRun, PipelineStatus
from models.jira import JiraTicket
from parsers.confluence_parser import _cell_text
from persistence.sqlite import UNKNOWN_USAGE_EMAIL, SQLiteConversationStore

TEAMS_EMAIL = "teams-user@example.com"
OUTLOOK = "aliased-user@example.com"


class _Ctx:
    def __init__(self, channel_data=None):
        self.activity = SimpleNamespace(channel_data=channel_data, from_property=SimpleNamespace(id="29:user"))
        self.sent = []

    async def send_activity(self, message):
        self.sent.append(message)


def _manager():
    m = cm.ConversationManager.__new__(cm.ConversationManager)
    m.member_email = None
    return m


def test_continuation_context_breaks_teamsinfo_lookup():
    """Reprodução: a atividade de continue_conversation não tem channel_data, então o
    TeamsInfo.get_member real falha e get_member_email devolvia None (origem do erro)."""
    assert asyncio.run(_manager().get_member_email(_Ctx(channel_data=None))) is None


def test_email_captured_in_original_turn_is_used_in_background(monkeypatch):
    calls = []

    async def get_member(ctx, member_id):
        calls.append(ctx.activity.channel_data)
        if ctx.activity.channel_data is None:
            raise TypeError("argument after ** must be a mapping, not NoneType")
        return SimpleNamespace(email=TEAMS_EMAIL, user_principal_name=None)

    monkeypatch.setenv("ENABLE_EMAIL_ALIAS", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(email_alias, "EMAIL_ALIASES", {TEAMS_EMAIL: OUTLOOK})
    monkeypatch.setattr(cm.TeamsInfo, "get_member", staticmethod(get_member))
    monkeypatch.setattr(cm.conversation_store, "is_admin", lambda email: email == OUTLOOK)
    m = _manager()
    assert asyncio.run(m.capture_member_email(_Ctx(channel_data={"tenant": {"id": "t"}}))) == OUTLOOK
    background_ctx = _Ctx(channel_data=None)
    assert asyncio.run(m.get_member_email(background_ctx)) == OUTLOOK
    assert asyncio.run(m.is_admin(background_ctx)) is True
    assert len(calls) == 1  # o turno em segundo plano não consulta o Teams de novo


def test_selecionar_paginas_falls_back_to_ticket_assignee(monkeypatch):
    monkeypatch.setenv("ENABLE_EMAIL_ALIAS", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(email_alias, "EMAIL_ALIASES", {TEAMS_EMAIL: OUTLOOK})
    pr = MergedPullRequest(id=1, titulo="t", autor="a", branch_origem="f", branch_destino="main", repo="r")
    ticket = JiraTicket(issue_id="1", issue_key="SCRUM-5", issue_url="u", summary="s", description="d", status="Done",
                        priority="M", reporter_email="", assignee_email="Teams-User@Example.com",
                        project_key="SCRUM", updated_by="", pull_requests=[pr])
    run = PipelineRun(run_id="r1", status=PipelineStatus.AWAITING_SERVICE_SELECTION, jira_ticket=ticket)
    seen = {}

    async def handle_selecionar_paginas(run_, manager, ctx, user_data, email):
        seen["email"] = email

    async def no_email(ctx):
        return None

    m = _manager()
    m.get_member_email = no_email
    m.pipeline = SimpleNamespace(run_store=SimpleNamespace(get=lambda rid: run),
                                 handle_selecionar_paginas=handle_selecionar_paginas, close=lambda: None)
    asyncio.run(m.handle_pipeline({"action": "gerar_rascunhos", "run_id": "r1", "ids_paginas": "622593"}, _Ctx()))
    assert seen["email"] == OUTLOOK


def test_token_usage_tolerates_missing_email_but_still_limits():
    store = SQLiteConversationStore(in_memory=True)
    store.record_token_usage(None, 600, 500)
    store.record_token_usage("", 10, 0)
    usage = store.check_threshold(None, __import__("datetime").date.today().strftime("%Y-%m"), 1000)
    assert usage["total_tokens_used"] == 1110 and usage["exceeded"] is True
    assert store.get_monthly_token_usage(UNKNOWN_USAGE_EMAIL, usage["billing_month"])["total_tokens"] == 1110
    store.record_token_usage("User@Example.com", 1, 1)
    assert store.get_monthly_token_usage("user@example.com", usage["billing_month"])["total_tokens"] == 2


def test_background_restores_channel_data_for_teamsinfo():
    seen = {}

    class Adapter:
        async def continue_conversation(self, reference, callback, bot_id=None, claims_identity=None):
            await callback(_Ctx(channel_data=None))

    async def handler(ctx):
        seen["channel_data"] = ctx.activity.channel_data

    async def run():
        await background.agendar(Adapter(), "app", "ref", handler, descricao="x", channel_data={"tenant": {"id": "t"}})

    asyncio.run(run())
    assert seen["channel_data"] == {"tenant": {"id": "t"}}


def test_cell_text_reads_confluence_internal_link_title():
    from bs4 import BeautifulSoup
    cell = BeautifulSoup('<td><ac:link><ri:page ri:content-title="API de Upload" ri:space-key="MOCK1"/></ac:link></td>',
                         "html.parser").td
    assert _cell_text(cell) == "API de Upload"
    assert _cell_text(BeautifulSoup("<td> texto </td>", "html.parser").td) == "texto"


@pytest.mark.parametrize("titulo,descricao,esperado", [
    ("API de Upload", "Desc", "API de Upload"), ("", "Desc", "Desc"), ("", "", "id 622593"),
])
def test_card_page_title_fallback(titulo, descricao, esperado):
    servico = InfoServico(id_servico="1", titulo="Serviço de Upload", chave_espaco="MOCK1",
                          paginas_documentacao=[InfoPaginaDocumentacao(id_pagina="622593", titulo_pagina=titulo,
                                                                       descricao_pagina=descricao, url_pagina="https://p")])
    run = SimpleNamespace(servicos_confluence=[servico])
    textos = [b["text"] for b in cards._blocos_servicos(run)]
    assert f"- Página [{esperado}](https://p)" in textos
