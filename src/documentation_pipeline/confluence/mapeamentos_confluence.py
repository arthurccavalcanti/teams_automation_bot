from __future__ import annotations

from typing import Any
from clients.confluence import ConfluenceClient
from teams_automation_bot.config import Settings
from models.confluence import (
    InfoPaginaDocumentacao,
    InfoServico,
    MapeamentoEspacoRepositorio,
)
from parsers.confluence_parser import (
    adicionar_linha_mapeamento_espacos,
    adicionar_linha_mapeamento_servico,
    adicionar_pagina_mapeamento_servico,
    parse_mapeamento_espacos,
    parse_mapeamento_servicos,
    criar_pagina_mapeamento_servicos_html,
)


def carregar_mapeamentos_espacos(confluence: ConfluenceClient,
                                 settings: Settings,) -> list[MapeamentoEspacoRepositorio]:
    page = confluence.get_page_by_title(
        settings.confluence_mapping_space_key,
        settings.confluence_project_map_page_title,
    )
    if not page:
        raise ValueError("Página de mapeamento de espaços não encontrada")
    return parse_mapeamento_espacos(page["body"]["storage"]["value"])


def adicionar_mapeamento_espaco(confluence: ConfluenceClient,
                                settings: Settings, mapeamento: MapeamentoEspacoRepositorio,) -> None:
    page = confluence.get_page_by_title(
        settings.confluence_mapping_space_key,
        settings.confluence_project_map_page_title,
    )
    if not page:
        raise ValueError("Página de mapeamento de espaços não encontrada")

    novo_corpo = adicionar_linha_mapeamento_espacos(
        page["body"]["storage"]["value"],
        mapeamento,
    )

    confluence.update_page(
        page_id=page["id"],
        titulo=page["title"],
        body_storage=novo_corpo,
        version_number=page["version"]["number"],
        message="Atualização de mapeamento de repositório-espaço",
    )

def _titulo_pagina_mapeamento_servicos(settings: Settings, chave_espaco: str) -> str:
    return f"{settings.confluence_service_map_page_title_prefix} - {chave_espaco}"


def _pagina_mapeamento_servicos_url(
    settings: Settings,
    chave_espaco: str,
    page_id: str,
) -> str:
    titulo = _titulo_pagina_mapeamento_servicos(settings, chave_espaco)
    slug = titulo.replace(" ", "+")
    return (
        f"{settings.atlassian_base_url}/wiki/spaces/{chave_espaco}"
        f"/pages/{page_id}/{slug}"
    )


def criar_pagina_mapeamento_servicos(confluence: ConfluenceClient,
                                     settings: Settings, chave_espaco: str) -> str:
    body_storage = criar_pagina_mapeamento_servicos_html(chave_espaco)
    titulo = _titulo_pagina_mapeamento_servicos(settings, chave_espaco)
    page = confluence.create_page(
        chave_espaco=chave_espaco,
        titulo=titulo,
        body_storage=body_storage,
    )
    return _pagina_mapeamento_servicos_url(settings, chave_espaco, str(page["id"]))


def get_pagina_mapeamento_servicos(confluence: ConfluenceClient, settings: Settings,
                                   chave_espaco: str) -> dict[str, Any]:
    titulo = _titulo_pagina_mapeamento_servicos(settings, chave_espaco)
    page = confluence.get_page_by_title(chave_espaco, titulo)
    if not page:
        page = confluence.get_page_by_title(settings.confluence_mapping_space_key, titulo)
    if not page:
        try:
            criar_pagina_mapeamento_servicos(confluence, settings, chave_espaco)
            page = confluence.get_page_by_title(chave_espaco, titulo)
        except Exception as e:
            raise ValueError(f"Erro ao criar página de mapeamento de serviços para {chave_espaco}: {e}") from e
    if not page:
        raise ValueError(f"Página de mapeamento de serviços não encontrada para {chave_espaco}")
    return page


def adicionar_mapeamento_servico(confluence: ConfluenceClient, settings: Settings,
                                 chave_espaco: str, servico: InfoServico,) -> None:
    page = get_pagina_mapeamento_servicos(confluence, settings, chave_espaco)

    updated = adicionar_linha_mapeamento_servico(
        page["body"]["storage"]["value"],
        servico,
        base_url=settings.atlassian_base_url,
    )
    confluence.update_page(
        page_id=page["id"],
        titulo=page["title"],
        body_storage=updated,
        version_number=page["version"]["number"],
        message="Atualização de mapeamento de serviço",
    )


def adicionar_mapeamento_pagina(confluence: ConfluenceClient, settings: Settings,
                                chave_espaco: str, id_servico: str, info_pagina: InfoPaginaDocumentacao,) -> None:

    page = get_pagina_mapeamento_servicos(confluence, settings, chave_espaco)

    updated = adicionar_pagina_mapeamento_servico(
        page["body"]["storage"]["value"],
        id_servico,
        info_pagina,
        chave_espaco=chave_espaco,
    )
    confluence.update_page(
        page_id=page["id"],
        titulo=page["title"],
        body_storage=updated,
        version_number=page["version"]["number"],
        message="Atualização de mapeamento de página de documentação",
    )

def get_servico_by_id(confluence: ConfluenceClient, settings: Settings,
                      id_servico: str, chave_espaco: str) -> InfoServico:
    page = get_pagina_mapeamento_servicos(confluence, settings, chave_espaco)
    servicos = parse_mapeamento_servicos(
        page["body"]["storage"]["value"],
        chave_espaco=chave_espaco,
    )
    for servico in servicos:
        if servico.id_servico == id_servico:
            return servico
    raise ValueError(f"Serviço {id_servico} não encontrado no espaço {chave_espaco}")

