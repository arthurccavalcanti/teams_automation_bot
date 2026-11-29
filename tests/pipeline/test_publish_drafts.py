import asyncio
from types import SimpleNamespace

import httpx
import pytest

import documentation_pipeline.pipeline as pipeline_mod
from clients.confluence import ConfluenceClient
from documentation_pipeline.confluence.crud_confluence import excluir_rascunho, publicar_rascunho
from documentation_pipeline.pipeline import DocumentationPipeline
from models.bitbucket import MergedPullRequest
from models.docs_pipeline import PipelineRun, PipelineStatus
from models.jira import JiraTicket


class FakeConfluence:
    def __init__(self, pages):
        self.pages = {p["id"]: p for p in pages}
        self.updates, self.deleted = [], []
        self.fail_delete = set()

    def get_page(self, page_id):
        return self.pages[page_id]

    def get_page_by_title(self, chave_espaco, titulo):
        return next((p for p in self.pages.values() if p["title"] == titulo), None)

    def update_page(self, *, page_id, titulo, body_storage, version_number, message=""):
        self.updates.append((page_id, titulo, version_number + 1))
        self.pages[page_id] = {**self.pages[page_id], "title": titulo, "version": {"number": version_number + 1}}
        return self.pages[page_id]

    def delete_page(self, page_id):
        if page_id in self.fail_delete:
            raise RuntimeError("403 Forbidden")
        self.deleted.append(page_id)


def _page(pid, title, version=1, space="MOCK1"):
    return {"id": pid, "title": title, "version": {"number": version}, "space": {"key": space}}


def test_raise_for_status_includes_confluence_message(caplog):
    settings = SimpleNamespace(atlassian_base_url="https://site.atlassian.net", atlassian_email="e", atlassian_api_token="t")
    client = ConfluenceClient(settings)
    client._client = httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(400, json={"statusCode": 400, "message": "A page with this title already exists"})))
    with pytest.raises(httpx.HTTPStatusError, match="A page with this title already exists") as info:
        client.update_page(page_id="1", titulo="x", body_storage="<p/>", version_number=1)
    assert "400" in str(info.value)
    assert "A page with this title already exists" in caplog.text


def test_delete_page_calls_delete():
    seen = []
    settings = SimpleNamespace(atlassian_base_url="https://site.atlassian.net", atlassian_email="e", atlassian_api_token="t")
    client = ConfluenceClient(settings)
    client._client = httpx.Client(transport=httpx.MockTransport(
        lambda req: seen.append((req.method, str(req.url))) or httpx.Response(204)))
    client.delete_page("42")
    assert seen == [("DELETE", "https://site.atlassian.net/wiki/rest/api/content/42")]


def test_publish_to_target_updates_only_target_and_keeps_title():
    cf = FakeConfluence([_page("655377", "Fluxo de login", 2), _page("900", "[RASCUNHO] Fluxo de login — SCRUM-5"),
                         _page("700", "[PUBLISHED] [RASCUNHO] Fluxo de login — SCRUM-5")])
    page = publicar_rascunho(cf, "900", "655377", "Fluxo de login", "<p>novo</p>")
    assert page["id"] == "655377"
    assert cf.updates == [("655377", "Fluxo de login", 3)]  # o rascunho não é renomeado


def test_publish_new_page_promotes_draft():
    cf = FakeConfluence([_page("900", "[RASCUNHO] Nova página — SCRUM-5")])
    page = publicar_rascunho(cf, "900", None, "Nova página", "<p>x</p>")
    assert page["title"] == "Nova página" and cf.updates == [("900", "Nova página", 2)]


def test_publish_new_page_title_clash_is_explained():
    cf = FakeConfluence([_page("900", "[RASCUNHO] Nova página — SCRUM-5"), _page("50", "Nova página")])
    with pytest.raises(ValueError, match="Já existe uma página com o título 'Nova página'"):
        publicar_rascunho(cf, "900", None, "Nova página", "<p>x</p>")
    assert cf.updates == []


def test_excluir_rascunho_never_deletes_published_pages():
    cf = FakeConfluence([_page("900", "[RASCUNHO] X — SCRUM-5"), _page("655377", "Fluxo de login")])
    assert excluir_rascunho(cf, "900") is True
    assert excluir_rascunho(cf, "655377") is False
    assert cf.deleted == ["900"]


class _Ctx:
    def __init__(self):
        self.sent = []

    async def send_activity(self, message):
        self.sent.append(message)


class _Store:
    def save(self, run):
        return run


def _run(status=PipelineStatus.AWAITING_APPROVAL):
    pr = MergedPullRequest(id=1, titulo="t", autor="a", branch_origem="f", branch_destino="main", repo="repo-mock-1")
    ticket = JiraTicket(issue_id="1", issue_key="SCRUM-5", issue_url="u", summary="s", description="d", status="Done",
                        priority="M", reporter_email="a@b.c", assignee_email="a@b.c", project_key="SCRUM",
                        updated_by="a@b.c", pull_requests=[pr])
    run = PipelineRun(run_id="r1", status=status, jira_ticket=ticket)
    run.ids_paginas_rascunho = ["900", "901", "902"]
    run.metadata["draft_targets"] = {
        "900": {"target_page_id": "655377", "final_title": "Fluxo de login", "body_storage": "<p>a</p>"},
        "901": {"target_page_id": None, "final_title": "Nova página", "body_storage": "<p>b</p>"},
        "902": {"target_page_id": "622593", "final_title": "API de Upload", "body_storage": "<p>c</p>"},
    }
    return run


def _pipeline(cf, monkeypatch):
    class FakeJira:
        def __init__(self, s):
            pass

        def adicionar_comentario(self, *a):
            pass

        def close(self):
            pass

    monkeypatch.setattr(pipeline_mod, "JiraClient", FakeJira)
    p = DocumentationPipeline.__new__(DocumentationPipeline)
    p.settings = SimpleNamespace(atlassian_base_url="https://site")
    p.run_store = _Store()
    p.confluence = cf
    return p


def _pages():
    return [_page("655377", "Fluxo de login", 2), _page("622593", "API de Upload", 2),
            _page("900", "[RASCUNHO] Fluxo de login — SCRUM-5"), _page("901", "[RASCUNHO] Nova página — SCRUM-5"),
            _page("902", "[RASCUNHO] API de Upload — SCRUM-5")]


def test_approve_deletes_drafts_but_not_promoted_page(monkeypatch):
    cf = FakeConfluence(_pages())
    run, ctx = _run(), _Ctx()
    asyncio.run(_pipeline(cf, monkeypatch).handle_aprovar_rascunhos(run, ctx, {"ids_paginas_rascunho": "900,901"}))
    assert run.status == PipelineStatus.PUBLISHED
    # 900: publicado no destino -> rascunho excluído; 901: promovido -> mantido; 902: não selecionado -> excluído
    assert sorted(cf.deleted) == ["900", "902"]
    assert "655377" not in cf.deleted and "901" not in cf.deleted
    assert any("Rascunhos excluídos: 2" in m for m in ctx.sent)


def test_approve_reports_delete_failures(monkeypatch):
    cf = FakeConfluence(_pages())
    cf.fail_delete = {"900"}
    run, ctx = _run(), _Ctx()
    asyncio.run(_pipeline(cf, monkeypatch).handle_aprovar_rascunhos(run, ctx, {"ids_paginas_rascunho": "900"}))
    assert run.status == PipelineStatus.PUBLISHED
    assert any("Não foi possível excluir os rascunhos" in m and "900" in m for m in ctx.sent)


def test_approve_publish_error_shows_confluence_message(monkeypatch):
    cf = FakeConfluence(_pages())

    def boom(**kwargs):
        raise httpx.HTTPStatusError("Confluence PUT ... -> 400: A page with this title already exists",
                                    request=httpx.Request("PUT", "https://x"), response=httpx.Response(400))
    cf.update_page = boom
    run, ctx = _run(), _Ctx()
    asyncio.run(_pipeline(cf, monkeypatch).handle_aprovar_rascunhos(run, ctx, {"ids_paginas_rascunho": "900"}))
    assert run.status == PipelineStatus.FAILED
    assert any("A page with this title already exists" in m for m in ctx.sent)
    assert cf.deleted == []


def test_reject_deletes_all_drafts(monkeypatch):
    cf = FakeConfluence(_pages())
    run, ctx = _run(), _Ctx()
    asyncio.run(_pipeline(cf, monkeypatch).handle_rejeitar_rascunhos(run, ctx))
    assert run.status == PipelineStatus.CANCELLED
    assert sorted(cf.deleted) == ["900", "901", "902"]
    assert "Rascunhos excluídos: 3" in ctx.sent[0]
