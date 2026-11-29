from __future__ import annotations

import logging
from typing import Any

import httpx

from teams_automation_bot.config import Settings
from tests.seed.mock_definitions import MOCK_JIRA_LABEL, MockJiraIssue

logger = logging.getLogger(__name__)


def _adf(text: str) -> dict[str, Any]:
    return {
        "type": "doc",
        "version": 1,
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
    }


class JiraSeed:
    """Cria (uma única vez) tickets mock atribuídos à conta dona do token."""

    def __init__(self, settings: Settings, project_key: str,
                 client: httpx.Client | None = None) -> None:
        self._project_key = project_key
        self._client = client or httpx.Client(
            base_url=f"{settings.atlassian_base_url}/rest/api/3",
            auth=(settings.atlassian_email, settings.atlassian_api_token),
            timeout=60.0,
        )

    def close(self) -> None:
        self._client.close()

    def _account_id(self) -> str:
        response = self._client.get("/myself")
        response.raise_for_status()
        return response.json()["accountId"]

    def _existing_summaries(self) -> dict[str, str]:
        response = self._client.post(
            "/search/jql",
            json={
                "jql": f'project = "{self._project_key}" AND labels = "{MOCK_JIRA_LABEL}"',
                "maxResults": 100,
                "fields": ["summary"],
            },
        )
        response.raise_for_status()
        return {
            (issue.get("fields") or {}).get("summary", ""): issue.get("key", "")
            for issue in response.json().get("issues", [])
        }

    def run(self, issues: list[MockJiraIssue], *, dry_run: bool = False) -> list[str]:
        if dry_run:
            for issue in issues:
                logger.info("[dry-run] Ticket Jira %s em %s", issue.summary, self._project_key)
            return []

        account_id = self._account_id()
        existing = self._existing_summaries()
        keys: list[str] = []
        for issue in issues:
            if issue.summary in existing:
                logger.info("Ticket Jira já existe: %s (%s)", existing[issue.summary], issue.summary)
                keys.append(existing[issue.summary])
                continue
            response = self._client.post(
                "/issue",
                json={
                    "fields": {
                        "project": {"key": self._project_key},
                        "summary": issue.summary,
                        "description": _adf(issue.description),
                        "issuetype": {"name": issue.issue_type},
                        "labels": [MOCK_JIRA_LABEL],
                        "assignee": {"id": account_id},
                    }
                },
            )
            response.raise_for_status()
            key = response.json()["key"]
            logger.info("Ticket Jira criado: %s (%s)", key, issue.summary)
            keys.append(key)
        return keys
