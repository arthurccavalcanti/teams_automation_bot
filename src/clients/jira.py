from __future__ import annotations

from typing import Any
import httpx

from teams_automation_bot.config import Settings

class JiraClient:

    def __init__(self, settings: Settings) -> None:
        self._base = f"{settings.atlassian_base_url}/rest/api/3"
        self._auth = (settings.atlassian_email, settings.atlassian_api_token)
        self._client = httpx.Client(timeout=60.0, auth=self._auth)

    def close(self) -> None:
        self._client.close()

    def adicionar_comentario(self, issue_key: str, body_adf_or_text: str) -> None:
        payload = {
            "body": {
                "type": "doc",
                "version": 1,
                "content": [
                    {
                        "type": "paragraph",
                        "content": [{"type": "text", "text": body_adf_or_text}],
                    }
                ],
            }
        }
        response = self._client.post(f"{self._base}/issue/{issue_key}/comment", json=payload)
        response.raise_for_status()

    def get_active_tickets_by_email(self, email: str) -> list[dict[str, Any]]:
        jql = f'assignee = "{email}" AND statusCategory != Done ORDER BY updated DESC'
        return self._search_issues(jql)

    def get_account_id_by_email(self, email: str) -> str | None:
        response = self._client.get(f"{self._base}/user/search", params={"query": email})
        response.raise_for_status()
        users = response.json()
        
        if users:
            return users[0].get("accountId")
        return None

    def get_active_tickets_by_account_id(self, account_id: str) -> list[dict[str, Any]]:
        jql = f'assignee = "{account_id}" AND statusCategory != Done ORDER BY updated DESC'
        return self._search_issues(jql)

    def _search_issues(self, jql: str) -> list[dict[str, Any]]:
        payload = {
            "jql": jql,
            "maxResults": 30,
            "fields": ["summary", "status", "priority"],
        }
        response = self._client.post(f"{self._base}/search/jql", json=payload)
        response.raise_for_status()
        return response.json().get("issues", [])