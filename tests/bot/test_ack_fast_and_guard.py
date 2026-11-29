import asyncio
import logging
from types import SimpleNamespace

import teams_automation_bot.teams_bot as tb
from teams_automation_bot import background
from teams_automation_bot.pipeline_guard import ACTION_STATUSES, RunLocks, acao_permitida, run_locks
from models.docs_pipeline import PipelineStatus as S

EMAIL_TESTE="meu_email@mailcom"

def test_every_pipeline_action_has_allowed_statuses():
    assert set(tb.PIPELINE_ACTIONS) <= set(ACTION_STATUSES)


def test_action_status_rules():
    assert acao_permitida("listar_espacos", S.RECEIVED)
    assert not acao_permitida("listar_espacos", S.AWAITING_SPACE_SELECTION)
    assert acao_permitida("criar_servicos", S.AWAITING_SERVICE_SELECTION)
    assert not acao_permitida("criar_servicos", S.AWAITING_SPACE_SELECTION)
    assert not acao_permitida("aprovar_rascunhos", S.GENERATING)
    assert not acao_permitida("cancelar", S.PUBLISHED)
    assert not acao_permitida("acao_desconhecida", S.RECEIVED)


def test_run_locks():
    locks = RunLocks()
    assert locks.try_acquire("r") and not locks.try_acquire("r")
    locks.release("r")
    assert locks.try_acquire("r")


class _Ctx:
    def __init__(self):
        self.sent = []
        self.activity = SimpleNamespace()

    async def send_activity(self, message):
        self.sent.append(message)


class _FakeAdapter:
    def __init__(self):
        self.ctx = _Ctx()
        self.ctx.activity = SimpleNamespace(channel_data=None)

    async def continue_conversation(self, reference, callback, bot_id=None, claims_identity=None):
        await callback(self.ctx)


def _bot(reply=False):
    bot = tb.TeamsBot.__new__(tb.TeamsBot)
    bot.settings = SimpleNamespace(microsoft_app_id="app", pipeline_reply_on_invalid_action=reply)
    bot.adapter = _FakeAdapter()
    return bot


class _Manager:
    def __init__(self, status, gate=None):
        self.handled = []
        self.gate = gate
        run = SimpleNamespace(status=status)
        self.pipeline = SimpleNamespace(run_store=SimpleNamespace(get=lambda run_id: run))

    async def capture_member_email(self, ctx):
        self.member_email = EMAIL_TESTE
        return self.member_email

    async def handle_pipeline(self, user_data, ctx):
        if self.gate:
            await self.gate.wait()
        self.handled.append(user_data["action"])
        await ctx.send_activity("feito")


def _patch_reference(monkeypatch):
    monkeypatch.setattr(tb.TurnContext, "get_conversation_reference", staticmethod(lambda activity: "ref"))


def test_invalid_status_is_ignored_silently(monkeypatch, caplog):
    _patch_reference(monkeypatch)
    bot, mgr, ctx = _bot(), _Manager(S.AWAITING_SERVICE_SELECTION), _Ctx()
    caplog.set_level(logging.WARNING)
    asyncio.run(bot._agendar_acao_pipeline(mgr, {"action": "criar_espacos", "run_id": "r-inv"}, ctx,
                                           "criar_espacos", "r-inv"))
    assert ctx.sent == [] and mgr.handled == []
    assert "ignorada" in caplog.text


def test_valid_action_acks_fast_and_runs_in_background(monkeypatch):
    _patch_reference(monkeypatch)

    async def scenario():
        gate = asyncio.Event()
        bot, mgr, ctx = _bot(), _Manager(S.RECEIVED, gate), _Ctx()
        data = {"action": "listar_espacos", "run_id": "r-ok"}
        await bot._agendar_acao_pipeline(mgr, data, ctx, "listar_espacos", "r-ok")
        # Retornou antes do processamento terminar: só o "Processando…" foi enviado.
        assert ctx.sent == ["Processando…"] and mgr.handled == []
        assert run_locks.is_locked("r-ok")
        # Clique duplo enquanto processa: ignorado.
        ctx2 = _Ctx()
        await bot._agendar_acao_pipeline(mgr, data, ctx2, "listar_espacos", "r-ok")
        assert ctx2.sent == []
        gate.set()
        await asyncio.gather(*list(background._tasks))
        assert mgr.handled == ["listar_espacos"]
        assert bot.adapter.ctx.sent == ["feito"]
        assert not run_locks.is_locked("r-ok")

    asyncio.run(scenario())


def test_background_errors_are_logged_and_reported(caplog):
    async def scenario():
        adapter = _FakeAdapter()
        released = []

        async def handler(ctx):
            raise RuntimeError("falhou feio")

        task = background.agendar(adapter, "app", "ref", handler, descricao="a ação da pipeline",
                                  on_finally=lambda: released.append(True))
        await task
        return adapter, released

    caplog.set_level(logging.ERROR)
    adapter, released = asyncio.run(scenario())
    assert adapter.ctx.sent == ["Houve um erro ao processar a ação da pipeline: falhou feio"]
    assert "falhou feio" in caplog.text and released == [True]
