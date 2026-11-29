from __future__ import annotations

import logging
from models.docs_pipeline import PipelineRun
from bot_cards.formatting import fatos, finalizar_card, lista, texto, titulo

logger = logging.getLogger(__name__)


def construir_card_confirmacao_pipeline(run: PipelineRun) -> dict:
    jira_ticket = run.jira_ticket
    repos = ", ".join([pr.repo for pr in jira_ticket.pull_requests])

    card = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.v.vNext.schema.json",
        "version": "1.5.0",
        "body": [
            {
                "type": "Container",
                "items": [
                    titulo(f"Olá, o chamado {jira_ticket.issue_key} foi concluído."),
                    fatos([
                        ("URL", f"[{jira_ticket.issue_key}]({jira_ticket.issue_url})"),
                        ("Resumo", jira_ticket.summary),
                        ("Projetos modificados", repos),
                    ]),
                    texto("Deseja gerar documentação para as mudanças introduzidas na atividade?", weight="Bolder", spacing="Medium"),
                ],
            }
        ],
        "actions": [
            {"type": "Action.Submit", "title": "Sim", "data": {"action": "listar_espacos", "run_id": run.run_id}},
            {"type": "Action.Submit", "title": "Não", "data": {"action": "cancelar", "run_id": run.run_id}},
        ],
    }
    finalizar_card(card)
    _log_construcao(run, card)
    return card

# ====================
# ESPAÇOS CONFLUENCE
# ==================== 

def construir_card_requests_criacao_espacos(run: PipelineRun) -> dict:
    repos = run.espacos_confluence.repositorios_nao_mapeados
    card = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.v.vNext.schema.json",
        "version": "1.5.0",
        "body": [
            {
                "type": "Container",
                "items": [
                    titulo("Criar espaços Confluence"),
                    texto("Aviso: Não foram encontrados espaços Confluence para os seguintes repositórios:",
                          weight="Bolder", color="Warning"),
                    lista(list(repos)),
                    texto("Ao criar novos espaços, eles serão automaticamente relacionados com os repositórios informados. Cada espaço Confluence contém a documentação de no máximo um repositório."),
                    texto("Preencha os campos abaixo para criar os espaços. Selecione um repositório por espaço."),
                ],
            }
        ]
    }
    
    choices = [{"title": repo, "value": repo} for repo in repos]
    
    for i in range(len(repos)):
        container = {
            "type": "Container",
            "id": f"container_novo_espaco_{i}",
            "isVisible": i == 0,
            "items": [
                {
                    "type": "Input.ChoiceSet",
                    "id": f"novo_espaco_repo_{i}",
                    "label": "Repositório do novo espaço",
                    "isMultiSelect": False,
                    "choices": choices
                },
                {
                    "type": "Input.Text",
                    "id": f"novo_espaco_chave_{i}",
                    "label": "Chave do novo espaço",
                    "placeholder": "ex: projetonovo"
                },
                {
                    "type": "Input.Text",
                    "id": f"novo_espaco_titulo_{i}",
                    "label": "Título do espaço",
                    "placeholder": "Projeto Novo"
                },
                {
                    "type": "Input.Text",
                    "id": f"novo_espaco_descricao_{i}",
                    "label": "Descrição do espaço",
                    "placeholder": "ex. Documentação para o novo projeto...",
                    "isMultiline": True
                }
            ]
        }
        card["body"].append(container)
        
        if i > 0:
            btn_toggle = {
                "type": "ActionSet",
                "actions": [
                    {
                        "type": "Action.ToggleVisibility",
                        "title": f"➕ Mostrar/Ocultar Card nº {i+1}",
                        "targetElements": [f"container_novo_espaco_{i}"]
                    }
                ]
            }
            card["body"].append(btn_toggle)

    card["actions"] = [
        {"type": "Action.Submit", "title": "Criar espaços", "data": {"action": "criar_espacos", "run_id": run.run_id}},
        {"type": "Action.Submit", "title": "Cancelar automação", "data": {"action": "cancelar", "run_id": run.run_id}},
    ]
    return _set_pending_card(run, card)


def _rotulo_espaco(espaco: dict[str, str]) -> str:
    nome = (espaco.get("name") or "").strip()
    chave = (espaco.get("key") or "").strip()
    if nome and chave and nome != chave:
        return f"{nome} ({chave})"
    return nome or chave


def construir_card_prompt_criacao_ou_associacao(run: PipelineRun, *, permitir_criacao: bool = True) -> dict:
    repos = list(run.espacos_confluence.repositorios_nao_mapeados)
    espacos = [_rotulo_espaco(espaco) for espaco in run.espacos_confluence.espacos_nao_mapeados]
    run_id = run.run_id
    actions = [
        {
            "type": "Action.Submit",
            "title": "Associar repositórios a espaços existentes",
            "data": {"action": "enviar_inputs_associacao_espacos", "run_id": run_id},
        },
    ]
    if permitir_criacao:
        actions.append(
            {
                "type": "Action.Submit",
                "title": "Criar espaços para repositórios não mapeados",
                "data": {"action": "enviar_inputs_criacao_espacos", "run_id": run_id},
            }
        )
    elif run.espacos_confluence.repositorios_mapeados:
        actions.append(
            {
                "type": "Action.Submit",
                "title": "Continuar com espaços já mapeados",
                "data": {"action": "enviar_selecao_espacos", "run_id": run_id},
            }
        )
    actions.append(
        {"type": "Action.Submit", "title": "Cancelar automação", "data": {"action": "cancelar", "run_id": run_id}}
    )
    if permitir_criacao:
        pergunta = "Deseja criar espaços Confluence para repositórios não mapeados ou associar repositórios a espaços existentes?"
    else:
        pergunta = (
            "Associe os repositórios a espaços Confluence existentes. Ao fazer a associação, o espaço Confluence será atualizado quando o repositório for modificado e você autorizar a publicação da documentação. "
            "Apenas administradores podem criar novos espaços."
        )
    card = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.v.vNext.schema.json",
        "version": "1.5.0",
        "body": [
            {
                "type": "Container",
                "items": [
                    titulo("Espaços Confluence"),
                    titulo("Os seguintes repositórios não estão relacionados com nenhum espaço Confluence:", nivel=3),
                    lista(repos),
                    titulo("Os seguintes espaços Confluence não estão relacionados com nenhum repositório do Bitbucket:", nivel=3),
                    lista(espacos),
                    texto(pergunta, weight="Bolder", spacing="Medium"),
                ],
            }
        ],
        "actions": actions,
    }
    return _set_pending_card(run, card)


def construir_card_associar_espacos_repositorios(run: PipelineRun, bitbucket_workspace: str) -> dict:
    espaco_choices = [{"title": e.get("name") + f" ({e.get('key')})", "value": e.get("key")} for e in run.espacos_confluence.espacos_nao_mapeados]
    repo_choices = [{"title": f"[{repo}](https://bitbucket.org/{bitbucket_workspace}/{repo})",
                     "value": repo} for repo in run.espacos_confluence.repositorios_nao_mapeados]
    run_id = run.run_id
    card = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.v.vNext.schema.json",
        "version": "1.5.0",
        "body": [
            {
                "type": "Container",
                "items": [
                    titulo("Associar repositórios a espaços"),
                    texto("Associe repositórios aos espaços Confluence existentes. Selecione apenas um repositório por espaço. Ao fazer a associação, o espaço Confluence será atualizado quando o repositório for modificado e você autorizar a publicação da documentação."),
                ],
            }
        ]
    }
    
    for i in range(len(repo_choices)):
        container = {
            "type": "Container",
            "id": f"container_associacao_{i}",
            "isVisible": i == 0,
            "items": [
                {
                    "type": "Input.ChoiceSet",
                    "id": f"associacao_repo_{i}",
                    "label": "Repositório",
                    "isMultiSelect": False,
                    "choices": repo_choices
                },
                {
                    "type": "Input.ChoiceSet",
                    "id": f"associacao_espaco_{i}",
                    "label": "Espaço Confluence",
                    "isMultiSelect": False,
                    "choices": espaco_choices
                }
            ]
        }
        card["body"].append(container)
        
        if i > 0:
            btn_toggle = {
                "type": "ActionSet",
                "actions": [
                    {
                        "type": "Action.ToggleVisibility",
                        "title": f"➕ Mostrar/Ocultar Card nº {i+1}",
                        "targetElements": [f"container_associacao_{i}"]
                    }
                ]
            }
            card["body"].append(btn_toggle)

    card["actions"] = [
        {"type": "Action.Submit", "title": "Confirmar", "data": {"action": "associar_espacos_repositorios", "run_id": run_id}},
        {"type": "Action.Submit", "title": "Cancelar", "data": {"action": "cancelar", "run_id": run_id}},
    ]
    return _set_pending_card(run, card)


def construir_card_selecao_espacos(run: PipelineRun) -> dict:
    choices = [
        {
            "title": f"Chave espaço: {espaco.chave_espaco} → Repositório: {espaco.bitbucket_repo}",
            "value": f"{espaco.chave_espaco}",
        }
        for espaco in run.espacos_confluence.repositorios_mapeados
    ]
    card = {
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": [
            {
                "type": "Container",
                "items": [
                    titulo("Selecione os espaços Confluence que devem receber nova documentação:"),
                    lista([
                        f"Espaço: [{espaco.chave_espaco}]({espaco.url_espaco}) → Repositório: "
                        f"[{espaco.bitbucket_repo}]({espaco.url_bitbucket_repo})"
                        for espaco in run.espacos_confluence.repositorios_mapeados
                    ]),
                ],
            },
            {
                "type": "Input.ChoiceSet",
                "id": "selecionados",
                "label": "Espaços Confluence",
                "isMultiSelect": True,
                "choices": choices,
            },
        ],
        "actions":  [
            {"type": "Action.Submit", "title": "Selecionar Espaços", "data": {"action": "selecionar_espacos", "run_id": run.run_id}},
            {"type": "Action.Submit", "title": "Cancelar automação", "data": {"action": "cancelar", "run_id": run.run_id}},
        ]
    }
    return _set_pending_card(run, card)


# ===================
# SERVIÇOS CONFLUENCE
# ====================

def construir_card_prompt_criacao_servicos(run: PipelineRun) -> dict:
    run.servicos_confluence.sort(key=lambda x: x.chave_espaco)
    corpo = [titulo("Aqui estão os serviços dos espaços selecionados:"), *_blocos_servicos(run),
             texto("Deseja criar páginas para serviços não documentados?", weight="Bolder", spacing="Medium")]

    card = {
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": corpo,
        "actions": [
            {"type": "Action.Submit", "title": "Criar páginas para novos serviços", "data": {"action": "enviar_inputs_criacao_servicos", "run_id": run.run_id}},
            {"type": "Action.Submit", "title": "Selecionar páginas para atualizar documentação", "data": {"action": "enviar_prompt_criacao_paginas", "run_id": run.run_id}},
            {"type": "Action.Submit", "title": "Cancelar automação", "data": {"action": "cancelar", "run_id": run.run_id}},
        ]
    }
    return _set_pending_card(run, card)


def construir_card_requests_criacao_servicos(run: PipelineRun) -> dict:
    espaco_choices = _espacos_selecionados_choices(run)
    num_slots = max(3, len(espaco_choices))

    card = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.v.vNext.schema.json",
        "version": "1.5.0",
        "body": [
            {
                "type": "Container",
                "items": [
                    titulo("Criar serviços"),
                    texto("Preencha os campos abaixo para criar novas páginas de serviços."),
                ],
            }
        ],
    }

    for i in range(num_slots):
        container = {
            "type": "Container",
            "id": f"container_novo_servico_{i}",
            "isVisible": i == 0,
            "items": [
                {
                    "type": "Input.ChoiceSet",
                    "id": f"novo_servico_chave_espaco_{i}",
                    "label": "Espaço Confluence do novo serviço",
                    "isMultiSelect": False,
                    "choices": espaco_choices,
                },
                {
                    "type": "Input.Text",
                    "id": f"novo_servico_titulo_{i}",
                    "label": "Título do novo serviço",
                    "placeholder": "ex: Upload de Vídeos",
                },
                {
                    "type": "Input.Text",
                    "id": f"novo_servico_descricao_{i}",
                    "label": "Descrição",
                    "placeholder": "ex. Documentação para o serviço de upload de vídeos ...",
                    "isMultiline": True,
                },
                {
                    "type": "Input.Text",
                    "id": f"novo_servico_labels_{i}",
                    "label": "Labels (separados por vírgula) (opcional)",
                    "placeholder": "backend, api, upload",
                },
            ],
        }
        card["body"].append(container)

        if i > 0:
            card["body"].append(
                {
                    "type": "ActionSet",
                    "actions": [
                        {
                            "type": "Action.ToggleVisibility",
                            "title": f"➕ Mostrar/Ocultar Card nº {i + 1}",
                            "targetElements": [f"container_novo_servico_{i}"],
                        }
                    ],
                }
            )

    card["actions"] = [
        {"type": "Action.Submit", "title": "Criar serviços", "data": {"action": "criar_servicos", "run_id": run.run_id}},
        {"type": "Action.Submit", "title": "Cancelar automação", "data": {"action": "cancelar", "run_id": run.run_id}},
    ]
    return _set_pending_card(run, card)



# ===================
# PÁGINAS CONFLUENCE
# ====================

def construir_card_prompt_criacao_paginas(run: PipelineRun) -> dict:
    run.servicos_confluence.sort(key=lambda x: (x.chave_espaco, x.titulo))
    corpo = [titulo("Serviços e páginas mapeados:"), *_blocos_servicos(run),
             texto("Deseja criar novas páginas de documentação?", weight="Bolder", spacing="Medium")]

    actions = [
        {"type": "Action.Submit", "title": "Criar novas páginas", "data": {"action": "enviar_inputs_criacao_paginas", "run_id": run.run_id}},
        {"type": "Action.Submit", "title": "Associar páginas existentes a serviços", "data": {"action": "enviar_inputs_associacao_paginas", "run_id": run.run_id}},
        {"type": "Action.Submit", "title": "Cancelar automação", "data": {"action": "cancelar", "run_id": run.run_id}}
    ]

    if any(servico.paginas_documentacao for servico in run.servicos_confluence):
        actions.append(
            {"type": "Action.Submit", "title": "Selecionar páginas para atualizar", "data": {"action": "enviar_selecao_paginas", "run_id": run.run_id}}
        )

    card = {
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": corpo,
        "actions": actions,
    }
    return _set_pending_card(run, card)


def construir_card_requests_criacao_paginas(run: PipelineRun) -> dict:
    espaco_choices = _espacos_selecionados_choices(run)
    servico_choices = _servicos_choices(run)
    num_slots = max(3, len(servico_choices) or len(espaco_choices))

    card = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.v.vNext.schema.json",
        "version": "1.5.0",
        "body": [
            {
                "type": "Container",
                "items": [
                    titulo("Criar páginas de documentação"),
                    texto("Preencha os campos abaixo para criar novas páginas de documentação."),
                ],
            }
        ],
    }

    for i in range(num_slots):
        container = {
            "type": "Container",
            "id": f"container_nova_pagina_{i}",
            "isVisible": i == 0,
            "items": [
                {
                    "type": "Input.Text",
                    "id": f"nova_pagina_titulo_{i}",
                    "label": "Título da nova página",
                    "placeholder": "ex. Upload de Vídeos - Upload via portal",
                },
                {
                    "type": "Input.ChoiceSet",
                    "id": f"nova_pagina_servico_{i}",
                    "label": "Serviço da nova página",
                    "isMultiSelect": False,
                    "choices": servico_choices,
                },
                {
                    "type": "Input.Text",
                    "id": f"nova_pagina_descricao_{i}",
                    "label": "Descrição",
                    "placeholder": "ex. Documentação para o upload de vídeos via portal ...",
                    "isMultiline": True,
                },
                {
                    "type": "Input.Text",
                    "id": f"nova_pagina_labels_{i}",
                    "label": "Labels (separados por vírgula) (opcional)",
                    "placeholder": "manual, guia",
                },
            ],
        }
        card["body"].append(container)

        if i > 0:
            card["body"].append(
                {
                    "type": "ActionSet",
                    "actions": [
                        {
                            "type": "Action.ToggleVisibility",
                            "title": f"➕ Mostrar/Ocultar Card {i + 1}",
                            "targetElements": [f"container_nova_pagina_{i}"],
                        }
                    ],
                }
            )

    card["actions"] = [
        {"type": "Action.Submit", "title": "Criar páginas", "data": {"action": "criar_paginas", "run_id": run.run_id}},
        {"type": "Action.Submit", "title": "Cancelar automação", "data": {"action": "cancelar", "run_id": run.run_id}},
    ]
    return _set_pending_card(run, card)


def construir_card_associacao_paginas(run: PipelineRun, paginas: list[dict[str, str]]) -> dict:
    pagina_choices = [
        {
            "title": f"{pagina['chave_espaco']} → {pagina['title']}",
            "value": pagina["id"],
        }
        for pagina in paginas
    ]
    servico_choices = _servicos_choices(run)
    num_slots = max(1, min(len(pagina_choices), 5))

    card = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.v.vNext.schema.json",
        "version": "1.5.0",
        "body": [
            {
                "type": "Container",
                "items": [
                    titulo("Associar páginas a serviços"),
                    texto("Associe páginas existentes do Confluence aos serviços mapeados."),
                ],
            }
        ],
    }

    for i in range(num_slots):
        container = {
            "type": "Container",
            "id": f"container_associacao_pagina_{i}",
            "isVisible": i == 0,
            "items": [
                {
                    "type": "Input.ChoiceSet",
                    "id": f"associacao_pagina_{i}",
                    "label": "Página Confluence",
                    "isMultiSelect": False,
                    "choices": pagina_choices,
                },
                {
                    "type": "Input.ChoiceSet",
                    "id": f"associacao_servico_{i}",
                    "label": "Serviço",
                    "isMultiSelect": False,
                    "choices": servico_choices,
                },
            ],
        }
        card["body"].append(container)

        if i > 0:
            card["body"].append(
                {
                    "type": "ActionSet",
                    "actions": [
                        {
                            "type": "Action.ToggleVisibility",
                            "title": f"➕ Mostrar/Ocultar Associação {i + 1}",
                            "targetElements": [f"container_associacao_pagina_{i}"],
                        }
                    ],
                }
            )

    card["actions"] = [
        {"type": "Action.Submit", "title": "Confirmar associações", "data": {"action": "associar_paginas_a_servicos", "run_id": run.run_id}},
        {"type": "Action.Submit", "title": "Cancelar automação", "data": {"action": "cancelar", "run_id": run.run_id}},
    ]
    return _set_pending_card(run, card)


def construir_card_selecao_paginas(run: PipelineRun) -> dict:
    page_choices = []
    for servico in run.servicos_confluence:
        for doc in servico.paginas_documentacao:
            page_choices.append(
                {
                    "title": f"Espaço: {servico.chave_espaco} → Serviço: {servico.titulo} — Página {_titulo_doc(doc)}",
                    "value": doc.id_pagina,
                }
            )

    body: list[dict] = [
        titulo("Selecione as páginas a serem atualizadas:"),
        {
            "type": "Input.ChoiceSet",
            "id": "ids_paginas",
            "label": "Páginas de documentação",
            "isMultiSelect": True,
            "choices": page_choices,
        }
    ]

    actions = [
        {"type": "Action.Submit", "title": "Cancelar automação", "data": {"action": "cancelar", "run_id": run.run_id}},
        {"type": "Action.Submit", "title": "Gerar rascunhos", "data": {"action": "gerar_rascunhos", "run_id": run.run_id}},
    ]

    card = {
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": body,
        "actions": actions,
    }
    return _set_pending_card(run, card)


def construir_card_revisao_rascunhos(run: PipelineRun) -> dict:
    targets = run.metadata.get("draft_targets") or {}
    draft_choices = []
    facts = []
    for draft_id in run.ids_paginas_rascunho:
        target = targets.get(draft_id) or {}
        title = target.get("titulo_rascunho") or target.get("final_title") or draft_id
        draft_choices.append({"title": title, "value": draft_id})
        url = target.get("url")
        facts.append(f"[{title}]({url})" if url else title)
    card = {
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": [
            titulo(f"Revisar rascunhos — {run.jira_ticket.issue_key}"),
            lista(facts),
            texto("Aprovar publica os rascunhos selecionados (ou todos, se nenhum for selecionado) e exclui os rascunhos. "
                  "Rejeitar exclui todos os rascunhos sem publicar.", isSubtle=True),
            {
                "type": "Input.ChoiceSet",
                "id": "ids_paginas_rascunho",
                "label": "Rascunhos",
                "isMultiSelect": True,
                "choices": draft_choices,
            }
        ],
        "actions": [
            {"type": "Action.Submit", "title": "Aprovar", "data": {"action": "aprovar_rascunhos", "run_id": run.run_id}},
            {"type": "Action.Submit", "title": "Rejeitar", "data": {"action": "rejeitar_rascunhos", "run_id": run.run_id}},
        ],
    }
    return _set_pending_card(run, card)


# ==============
#   AUXILIARES
# ==============

def _titulo_doc(doc) -> str:
    return (doc.titulo_pagina or "").strip() or (doc.descricao_pagina or "").strip() or f"id {doc.id_pagina}"


def _blocos_servicos(run: PipelineRun) -> list[dict]:
    """Um subtítulo por serviço e a lista das suas páginas."""
    blocos: list[dict] = []
    for servico in run.servicos_confluence:
        blocos.append(titulo(f"Espaço: {servico.chave_espaco} → Serviço: {servico.titulo}", nivel=3))
        paginas = [
            f"Página [{_titulo_doc(doc)}]({doc.url_pagina})" if doc.url_pagina else f"Página {_titulo_doc(doc)}"
            for doc in servico.paginas_documentacao
        ]
        blocos.append(lista(paginas, vazio="Sem páginas"))
    return blocos


def _set_pending_card(run: PipelineRun, card: dict) -> dict:
    finalizar_card(card)
    run.metadata["pending_card"] = card
    _log_construcao(run, card)
    return card


def _log_construcao(run: PipelineRun, card: dict) -> None:
    email = run.jira_ticket.assignee_email or run.jira_ticket.reporter_email
    logger.info("Card %s preparado para execução %s (email=%s)", card, run.run_id, email)


def _espacos_selecionados_choices(run: PipelineRun) -> list[dict[str, str]]:
    run.espacos_confluence.espacos_selecionados.sort(key=lambda x: x.chave_espaco)
    return [
        {
            "title": f"{espaco.chave_espaco} ({espaco.bitbucket_repo})",
            "value": espaco.chave_espaco,
        }
        for espaco in run.espacos_confluence.espacos_selecionados
    ]


def _servicos_choices(run: PipelineRun) -> list[dict[str, str]]:
    run.servicos_confluence.sort(key=lambda x: (x.chave_espaco, x.titulo))
    return [
        {
            "title": f"{servico.chave_espaco} → {servico.titulo}",
            "value": servico.id_servico,
        }
        for servico in run.servicos_confluence
    ]