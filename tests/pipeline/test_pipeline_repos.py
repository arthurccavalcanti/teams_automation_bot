import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import documentation_pipeline.pipeline as pipeline_mod
from teams_automation_bot import teams_bot
from documentation_pipeline.pipeline import DocumentationPipeline, formatar_mensagem, repos_alterados
from models.bitbucket import MergedPullRequest, MudancasGit
from models.confluence import EspacosConfluence
from models.docs_pipeline import PipelineRun, PipelineStatus
from models.jira import JiraTicket

REPO_SLUG="my_repo"

def _pr(pr_id, repo):
    return MergedPullRequest(id=pr_id, titulo=f"PR {pr_id}", autor="Bob", branch_origem="feat",
                             branch_destino="main", repo=repo)


def _mudanca(pr):
    return MudancasGit(pr=pr, repo_url=f"https://bitbucket.org/{REPO_SLUG}/{pr.repo}")


def _run(prs, status=PipelineStatus.RECEIVED):
    ticket = JiraTicket(issue_id="1", issue_key="SCRUM-5", issue_url="https://x/browse/SCRUM-5", summary="s",
                        description="d", status="Done", priority="Medium", reporter_email="a@b.c",
                        assignee_email="a@b.c", project_key="SCRUM", updated_by="a@b.c", pull_requests=prs)
    return PipelineRun(run_id="run-1", status=status, jira_ticket=ticket)


class _Ctx:
    def __init__(self):
        self.sent = []

    async def send_activity(self, message):
        self.sent.append(message)


class _Store:
    def save(self, run):
        return run


def _pipeline():
    p = DocumentationPipeline.__new__(DocumentationPipeline)
    p.settings = SimpleNamespace(atlassian_base_url="https://site.atlassian.net", bitbucket_workspace=REPO_SLUG)
    p.run_store = _Store()
    p.bitbucket = SimpleNamespace(build_mudancas_git=lambda pull_request: _mudanca(pull_request))
    p.confluence = object()
    return p


def _no_indented_lines(text):
    return all(not line.startswith((" ", "\t")) for line in text.split("\n"))


def test_repos_alterados_uses_pr_repo_and_dedupes():
    mudancas = [_mudanca(_pr(1, "repo-mock-1")), _mudanca(_pr(2, "repo-mock-demo")),
                _mudanca(_pr(3, "repo-mock-1")), None]
    assert repos_alterados(mudancas) == ["repo-mock-1", "repo-mock-demo"]


def test_formatar_mensagem_has_no_leading_indentation():
    msg = formatar_mensagem("Repositórios alterados:", ["Repositório: [a](https://x/a)", "Repositório: [b](https://x/b)"])
    assert msg == "**Repositórios alterados:**\n\nRepositório: [a](https://x/a)\n\nRepositório: [b](https://x/b)"
    assert _no_indented_lines(msg)


def test_handle_listar_espacos_message_and_repo_list(monkeypatch):
    seen = {}

    def fake_listar(*, confluence, settings, repos):
        seen["repos"] = repos
        return EspacosConfluence()

    async def fake_card(self, run, conversation_manager, turn_context, is_admin):
        seen["card"] = True

    monkeypatch.setattr(pipeline_mod, "listar_espacos_por_repositorios", fake_listar)
    monkeypatch.setattr(DocumentationPipeline, "enviar_card_espacos", fake_card)

    run = _run([_pr(1, "repo-mock-1"), _pr(2, "repo-mock-1"), _pr(1, "repo-mock-demo")])
    ctx = _Ctx()
    asyncio.run(_pipeline().handle_listar_espacos(run, None, ctx))

    assert seen["repos"] == ["repo-mock-1", "repo-mock-demo"]
    assert seen.get("card") is True
    assert run.status == PipelineStatus.AWAITING_SPACE_SELECTION
    repo_msg = next(m for m in ctx.sent if m.startswith("**Repositórios alterados pela atividade:**"))
    assert F"[repo-mock-1](https://bitbucket.org/{REPO_SLUG}/repo-mock-1)" in repo_msg
    assert all(_no_indented_lines(m) for m in ctx.sent)


def test_menu_text_has_no_leading_indentation():
    assert _no_indented_lines(teams_bot.MENU_TEXT)
    assert "5. Digite '5'" in teams_bot.MENU_TEXT


def test_every_card_action_is_routed():
    src = Path(pipeline_mod.__file__).parents[1] / "bot_cards" / "documentation_pipeline_cards.py"
    card_actions = set(re.findall(r'"action":\s*"([a-z_]+)"', src.read_text(encoding="utf-8")))
    manager_src = (Path(pipeline_mod.__file__).parents[1] / "teams_automation_bot" / "conversation_manager.py").read_text(encoding="utf-8")
    for action in card_actions:
        assert action in teams_bot.PIPELINE_ACTIONS, action
        assert f'"{action}"' in manager_src, action


def test_aprovar_rascunhos_publishes_and_comments(monkeypatch):
    published, comments = [], []

    def fake_publicar(confluence, id_pagina_rascunho, id_pagina_destino, titulo_final, body_storage):
        published.append((id_pagina_rascunho, id_pagina_destino, titulo_final))
        return {"id": id_pagina_destino or id_pagina_rascunho, "title": titulo_final}

    class FakeJira:
        def __init__(self, settings):
            pass

        def adicionar_comentario(self, key, text):
            comments.append((key, text))

        def close(self):
            pass

    monkeypatch.setattr(pipeline_mod, "publicar_rascunho", fake_publicar)
    monkeypatch.setattr(pipeline_mod, "JiraClient", FakeJira)

    run = _run([_pr(1, "repo-mock-1")], status=PipelineStatus.AWAITING_APPROVAL)
    run.ids_paginas_rascunho = ["900"]
    run.metadata["draft_targets"] = {"900": {"target_page_id": "622593", "final_title": "API de Upload",
                                             "body_storage": "<p>x</p>"}}
    ctx = _Ctx()
    asyncio.run(_pipeline().handle_aprovar_rascunhos(run, ctx, {"ids_paginas_rascunho": "900"}))

    assert published == [("900", "622593", "API de Upload")]
    assert run.status == PipelineStatus.PUBLISHED
    assert comments and comments[0][0] == "SCRUM-5"
    assert any("Documentação publicada:" in m for m in ctx.sent)
    assert all(_no_indented_lines(m) for m in ctx.sent)


def test_aprovar_requires_awaiting_approval(monkeypatch):
    monkeypatch.setattr(pipeline_mod, "publicar_rascunho", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    run = _run([], status=PipelineStatus.RECEIVED)
    ctx = _Ctx()
    asyncio.run(_pipeline().handle_aprovar_rascunhos(run, ctx, {}))
    assert "não está aguardando aprovação" in ctx.sent[0]


def test_rejeitar_rascunhos_cancels():
    run = _run([], status=PipelineStatus.AWAITING_APPROVAL)
    ctx = _Ctx()
    asyncio.run(_pipeline().handle_rejeitar_rascunhos(run, ctx))
    assert run.status == PipelineStatus.CANCELLED
