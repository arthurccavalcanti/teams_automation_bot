#!/usr/bin/env python3
"""Configura a estrutura esperada do Confluence.

Por padrão, garante apenas o espaço de mapeamento (`CONFLUENCE_MAPPING_SPACE_KEY`)
e a página de mapeamento de espaços (`CONFLUENCE_PROJECT_MAP_PAGE_TITLE`) com a
tabela vazia no formato esperado pelo pipeline.

Opcionalmente, com `--space`, também cria (se não existir) o espaço de um
projeto, sua página vazia de mapeamento de serviços
(`{CONFLUENCE_SERVICE_MAP_PAGE_TITLE_PREFIX} - {SPACE}`) e a linha correspondente
no mapeamento de espaços.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from clients.confluence import ConfluenceClient
from models.confluence import MapeamentoEspacoRepositorio
from parsers.confluence_parser import (
    adicionar_linha_mapeamento_espacos,
    criar_pagina_mapeamento_espacos_html,
    criar_pagina_mapeamento_servicos_html,
)
from teams_automation_bot.config import Settings, get_settings

logger = logging.getLogger("setup_confluence")


def _validate_settings(settings: Settings) -> None:
    missing: list[str] = []
    checks = {
        "ATLASSIAN_BASE_URL": settings.atlassian_base_url,
        "ATLASSIAN_EMAIL": settings.atlassian_email,
        "ATLASSIAN_API_TOKEN": settings.atlassian_api_token,
        "CONFLUENCE_MAPPING_SPACE_KEY": settings.confluence_mapping_space_key,
        "CONFLUENCE_PROJECT_MAP_PAGE_TITLE": settings.confluence_project_map_page_title,
        "CONFLUENCE_SERVICE_MAP_PAGE_TITLE_PREFIX": settings.confluence_service_map_page_title_prefix,
    }
    for name, value in checks.items():
        if not (value or "").strip():
            missing.append(name)
    if missing:
        raise SystemExit(
            "Variáveis de ambiente ausentes (veja .env.example): " + ", ".join(missing)
        )


def _service_map_title(settings: Settings, space_key: str) -> str:
    return f"{settings.confluence_service_map_page_title_prefix} - {space_key}"


def _service_map_url(settings: Settings, space_key: str, page_id: str) -> str:
    slug = _service_map_title(settings, space_key).replace(" ", "+")
    return f"{settings.atlassian_base_url}/wiki/spaces/{space_key}/pages/{page_id}/{slug}"


def _ensure_space(
    confluence: ConfluenceClient,
    *,
    key: str,
    name: str,
    description: str,
    existing_keys: set[str],
    dry_run: bool,
) -> None:
    if key in existing_keys:
        logger.info("Espaço Confluence já existe: %s", key)
        return
    if dry_run:
        logger.info("[dry-run] Criaria espaço Confluence %s (%s)", key, name)
        return
    confluence.create_space(key=key, name=name, description=description)
    existing_keys.add(key)
    logger.info("Espaço Confluence criado: %s", key)


def _ensure_project_map_page(
    settings: Settings,
    confluence: ConfluenceClient,
    *,
    dry_run: bool,
) -> dict | None:
    space_key = settings.confluence_mapping_space_key
    title = settings.confluence_project_map_page_title
    page = confluence.get_page_by_title(space_key, title)
    if page:
        logger.info("Página de mapeamento de espaços já existe: %s", title)
        return page
    if dry_run:
        logger.info("[dry-run] Criaria página '%s' no espaço %s", title, space_key)
        return None
    page = confluence.create_page(
        chave_espaco=space_key,
        titulo=title,
        body_storage=criar_pagina_mapeamento_espacos_html(),
    )
    logger.info("Página de mapeamento de espaços criada: %s", title)
    return page


def _ensure_project_service_map(
    settings: Settings,
    confluence: ConfluenceClient,
    *,
    space_key: str,
    space_name: str,
    repo_slug: str,
    notas: str,
    existing_keys: set[str],
    dry_run: bool,
) -> None:
    _ensure_space(
        confluence,
        key=space_key,
        name=space_name or space_key,
        description=f"Documentação técnica do espaço {space_key}",
        existing_keys=existing_keys,
        dry_run=dry_run,
    )

    service_title = _service_map_title(settings, space_key)
    service_page = None if dry_run and space_key not in existing_keys else confluence.get_page_by_title(space_key, service_title)
    if service_page:
        logger.info("Página de mapeamento de serviços já existe: %s", service_title)
        service_page_id = str(service_page["id"])
    elif dry_run:
        logger.info("[dry-run] Criaria página '%s' no espaço %s", service_title, space_key)
        service_page_id = "<page_id>"
    else:
        created = confluence.create_page(
            chave_espaco=space_key,
            titulo=service_title,
            body_storage=criar_pagina_mapeamento_servicos_html(space_key),
        )
        service_page_id = str(created["id"])
        logger.info("Página de mapeamento de serviços criada: %s", service_title)

    project_map = confluence.get_page_by_title(
        settings.confluence_mapping_space_key,
        settings.confluence_project_map_page_title,
    )
    if dry_run:
        logger.info(
            "[dry-run] Registraria espaço %s (repo=%s) na página de mapeamento de espaços",
            space_key,
            repo_slug or "-",
        )
        return

    if not project_map:
        raise RuntimeError("Página de mapeamento de espaços não encontrada após criação.")

    body = project_map["body"]["storage"]["value"]
    if space_key in body:
        logger.info("Espaço %s já está listado no mapeamento de espaços.", space_key)
        return

    mapeamento = MapeamentoEspacoRepositorio(
        chave_espaco=space_key,
        url_espaco=f"{settings.atlassian_base_url}/wiki/spaces/{space_key}",
        bitbucket_repo=repo_slug,
        pagina_mapeamento_servicos=_service_map_url(settings, space_key, service_page_id),
        notas=notas,
    )
    new_body = adicionar_linha_mapeamento_espacos(body, mapeamento)
    confluence.update_page(
        page_id=project_map["id"],
        titulo=settings.confluence_project_map_page_title,
        body_storage=new_body,
        version_number=project_map["version"]["number"],
        message=f"Adiciona espaço {space_key} ao mapeamento",
    )
    logger.info("Espaço %s adicionado ao mapeamento de espaços.", space_key)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--space",
        default="",
        help="Chave opcional de um espaço de projeto para criar a página vazia de mapeamento de serviços e registrá-la",
    )
    parser.add_argument(
        "--space-name",
        default="",
        help="Nome do espaço do projeto (usado se --space precisar ser criado)",
    )
    parser.add_argument(
        "--repo",
        default="",
        help="Slug ou URL do repositório Bitbucket associado ao espaço (opcional, usado com --space)",
    )
    parser.add_argument(
        "--notas",
        default="",
        help="Texto da coluna Notas no mapeamento de espaços (opcional, usado com --space)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Exibe as ações planejadas sem chamar a API do Confluence",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    settings = get_settings()
    _validate_settings(settings)

    confluence = ConfluenceClient(settings)
    try:
        existing_keys = {item["key"] for item in confluence.list_spaces()}
        _ensure_space(
            confluence,
            key=settings.confluence_mapping_space_key,
            name="Mapeamento de Projetos",
            description="Espaço de mapeamento entre espaços do Confluence e repositórios do Bitbucket",
            existing_keys=existing_keys,
            dry_run=args.dry_run,
        )
        _ensure_project_map_page(settings, confluence, dry_run=args.dry_run)

        space_key = args.space.strip()
        if space_key:
            _ensure_project_service_map(
                settings,
                confluence,
                space_key=space_key,
                space_name=args.space_name.strip(),
                repo_slug=args.repo.strip(),
                notas=args.notas.strip(),
                existing_keys=existing_keys,
                dry_run=args.dry_run,
            )
    finally:
        confluence.close()

    logger.info("Setup do Confluence concluído.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
