from bot_cards import documentation_pipeline_cards as cards
from bot_cards.documentation_info import construir_card_selecionar_servico
from models.bitbucket import MergedPullRequest
from models.confluence import EspacosConfluence, InfoPaginaDocumentacao, InfoServico, MapeamentoEspacoRepositorio
from models.docs_pipeline import PipelineRun, PipelineStatus
from models.jira import JiraTicket

EMAIL="a@b.c"

def _run():
    pr = MergedPullRequest(id=1, titulo="t", autor="a", branch_origem="f", branch_destino="main", repo="repo-mock-1")
    ticket = JiraTicket(issue_id="1", issue_key="SCRUM-5", issue_url="https://x/browse/SCRUM-5",
                        summary="[MOCK] Validar tamanho máximo no Serviço de Upload", description="d", status="Done",
                        priority="M", reporter_email=EMAIL, assignee_email=EMAIL, project_key="SCRUM",
                        updated_by="a@b.c", pull_requests=[pr])
    run = PipelineRun(run_id="r1", status=PipelineStatus.RECEIVED, jira_ticket=ticket)
    mapeamento = MapeamentoEspacoRepositorio(chave_espaco="MOCK1", url_espaco="https://s/MOCK1",
                                             bitbucket_repo="repo-mock-1", url_bitbucket_repo="https://b/r")
    run.espacos_confluence = EspacosConfluence(
        repositorios_mapeados=[mapeamento], repositorios_nao_mapeados=["repo-x"],
        espacos_disponiveis=[{"key": "MOCKDEMO", "name": "Mock Demo"}],
        espacos_nao_mapeados=[{"key": "MOCKDEMO", "name": "Mock Demo"}], espacos_selecionados=[mapeamento])
    run.servicos_confluence = [
        InfoServico(id_servico="589825", titulo="Serviço de Upload", chave_espaco="MOCK1",
                    paginas_documentacao=[InfoPaginaDocumentacao(id_pagina="622593", titulo_pagina="API de Upload")]),
        InfoServico(id_servico="8257537", titulo="Meu novo serviço", chave_espaco="MOCK1"),
    ]
    run.ids_paginas_rascunho = ["900"]
    run.metadata["draft_targets"] = {"900": {"titulo_rascunho": "[RASCUNHO] API de Upload — SCRUM-5", "url": "https://p/900"}}
    return run


def _all_cards():
    run = _run()
    return {
        "confirmacao": cards.construir_card_confirmacao_pipeline(run),
        "criacao_espacos": cards.construir_card_requests_criacao_espacos(run),
        "criacao_ou_associacao": cards.construir_card_prompt_criacao_ou_associacao(run),
        "associar_espacos": cards.construir_card_associar_espacos_repositorios(run, "ws"),
        "selecao_espacos": cards.construir_card_selecao_espacos(run),
        "prompt_servicos": cards.construir_card_prompt_criacao_servicos(run),
        "criacao_servicos": cards.construir_card_requests_criacao_servicos(run),
        "prompt_paginas": cards.construir_card_prompt_criacao_paginas(run),
        "criacao_paginas": cards.construir_card_requests_criacao_paginas(run),
        "associacao_paginas": cards.construir_card_associacao_paginas(run, [{"id": "1", "title": "P", "chave_espaco": "MOCK1"}]),
        "selecao_paginas": cards.construir_card_selecao_paginas(run),
        "revisao": cards.construir_card_revisao_rascunhos(run),
        "servico_info": construir_card_selecionar_servico(list(run.servicos_confluence)),
    }


def _walk(node):
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)


def test_all_cards_wrap_text_and_use_v15_with_heading():
    for name, card in _all_cards().items():
        assert card["version"] == "1.5", name
        assert card["msteams"]["width"] == "Full", name
        blocks = [n for n in _walk(card["body"]) if n.get("type") == "TextBlock"]
        assert blocks, name
        assert all(b.get("wrap") is True for b in blocks), name
        assert any(b.get("style") == "heading" for b in blocks), name
        for b in blocks:
            assert not b["text"].startswith(('"', " ", "\n")), (name, b["text"][:40])
            assert all(not line.startswith((" ", "\t")) for line in b["text"].split("\n")), (name, b["text"][:60])
        for choice_set in (n for n in _walk(card["body"]) if n.get("type") == "Input.ChoiceSet"):
            assert choice_set.get("wrap") is True, name


def test_confirmation_card_structure():
    card = _all_cards()["confirmacao"]
    items = card["body"][0]["items"]
    assert items[0]["style"] == "heading" and items[0]["text"] == "Olá, o chamado SCRUM-5 foi concluído."
    facts = {f["title"]: f["value"] for f in items[1]["facts"]}
    assert facts["Projetos modificados"] == "repo-mock-1"
    assert facts["URL"] == "[SCRUM-5](https://x/browse/SCRUM-5)"
    assert items[2]["text"] == "Deseja gerar documentação para as mudanças introduzidas na atividade?"


def test_services_list_uses_one_line_per_page():
    card = _all_cards()["prompt_servicos"]
    texts = [n["text"] for n in _walk(card["body"]) if n.get("type") == "TextBlock"]
    assert "Espaço: MOCK1 → Serviço: Serviço de Upload" in texts
    assert "- Página API de Upload" in texts
    assert "Sem páginas" in texts
