#!/usr/bin/env python3
"""Popula páginas de mapeamento do Confluence, repositórios Bitbucket mock e PRs de exemplo para testes locais/dev."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))  # para importar tests.seed

from teams_automation_bot.config import get_settings
from clients.confluence import ConfluenceClient
from tests.seed.bitbucket_seed import BitbucketSeedClient
from tests.seed.confluence_seed import ConfluenceSeed
from tests.seed.jira_seed import JiraSeed
from tests.seed.mock_definitions import MOCK_JIRA_ISSUES, MOCK_OPEN_PULL_REQUESTS, MOCK_PROJECTS


def _validate_settings(skip_bitbucket: bool, skip_confluence: bool) -> None:
    settings = get_settings()
    missing: list[str] = []
    if not skip_confluence:
        for name in (
            "ATLASSIAN_BASE_URL",
            "ATLASSIAN_EMAIL",
            "ATLASSIAN_API_TOKEN",
            "CONFLUENCE_MAPPING_SPACE_KEY",
            "CONFLUENCE_PROJECT_MAP_PAGE_TITLE",
        ):
            if not _settings_attr(settings, name):
                missing.append(name)
    if not skip_bitbucket:
        for name in ("BITBUCKET_WORKSPACE", "BITBUCKET_EMAIL", "BITBUCKET_TOKEN"):
            if not _settings_attr(settings, name):
                missing.append(name)
    if missing:
        raise SystemExit(
            "Variáveis de ambiente ausentes (veja .env.example): " + ", ".join(missing)
        )


def _settings_attr(settings, env_name: str) -> str:
    key = env_name.lower()
    mapping = {
        "atlassian_base_url": settings.atlassian_base_url,
        "atlassian_email": settings.atlassian_email,
        "atlassian_api_token": settings.atlassian_api_token,
        "confluence_mapping_space_key": settings.confluence_mapping_space_key,
        "confluence_project_map_page_title": settings.confluence_project_map_page_title,
        "bitbucket_workspace": settings.bitbucket_workspace,
        "bitbucket_email": settings.bitbucket_email,
        "bitbucket_token": settings.bitbucket_token,
    }
    return (mapping.get(key) or "").strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Exibe as ações planejadas sem chamar as APIs da Atlassian",
    )
    parser.add_argument("--skip-bitbucket", action="store_true")
    parser.add_argument("--skip-confluence", action="store_true")
    parser.add_argument(
        "--skip-jira",
        action="store_true",
        help="Não cria os tickets Jira mock atribuídos a ATLASSIAN_EMAIL",
    )
    parser.add_argument(
        "--jira-project",
        default=os.getenv("JIRA_PROJECT_KEY", ""),
        help="Chave do projeto Jira para os tickets mock (padrão: JIRA_PROJECT_KEY); ignorado se vazio",
    )
    parser.add_argument(
        "--no-merge-pr",
        action="store_true",
        help="Mantém os pull requests abertos em vez de fazer merge",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    _validate_settings(args.skip_bitbucket, args.skip_confluence)
    settings = get_settings()

    if not args.skip_bitbucket:
        bitbucket = BitbucketSeedClient(settings)
        try:
            for project in MOCK_PROJECTS:
                bitbucket.seed_repository_content(
                    project,
                    dry_run=args.dry_run,
                    merge_pr=not args.no_merge_pr,
                )
            for open_pr in MOCK_OPEN_PULL_REQUESTS:
                bitbucket.seed_open_pull_request(open_pr, dry_run=args.dry_run)
        finally:
            bitbucket.close()

    if not args.skip_confluence:
        confluence = ConfluenceClient(settings)
        try:
            ConfluenceSeed(settings, confluence).run(dry_run=args.dry_run)
        finally:
            confluence.close()

    if not args.skip_jira:
        project_key = (args.jira_project or "").strip()
        if not project_key:
            logging.info("Tickets Jira mock ignorados: informe --jira-project ou JIRA_PROJECT_KEY.")
        else:
            jira = JiraSeed(settings, project_key)
            try:
                jira.run(MOCK_JIRA_ISSUES, dry_run=args.dry_run)
            finally:
                jira.close()

    logging.info("Seed concluído.")


if __name__ == "__main__":
    main()
