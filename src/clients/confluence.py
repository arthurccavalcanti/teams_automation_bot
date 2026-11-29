from __future__ import annotations

import logging

import httpx
from typing import Any

from teams_automation_bot.config import Settings


logger = logging.getLogger(__name__)


def _detalhe_erro(response: httpx.Response) -> str:
    """Mensagem de erro devolvida pelo Confluence (campo `message` do JSON ou texto bruto)."""
    try:
        data = response.json()
    except ValueError:
        return response.text[:500]
    if isinstance(data, dict):
        return str(data.get("message") or data.get("data") or data)[:500]
    return str(data)[:500]


class ConfluenceClient:

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._base = f"{settings.atlassian_base_url}/wiki/rest/api"
        self._auth = (settings.atlassian_email, settings.atlassian_api_token)
        self._client = httpx.Client(
            timeout=60.0,
            auth=self._auth,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.status_code == 403 and "cannot access Confluence" in response.text:
            email = self._settings.atlassian_email
            raise RuntimeError(
                "A conta atual não tem acesso ao Confluence neste site."
            ) from httpx.HTTPStatusError(
                "403 Forbidden: caller cannot access Confluence",
                request=response.request,
                response=response,
            )
        if response.is_error:
            detalhe = _detalhe_erro(response)
            request = response.request
            logger.error(
                "Confluence %s %s -> %s: %s",
                request.method, request.url, response.status_code, detalhe,
            )
            raise httpx.HTTPStatusError(
                f"Confluence {request.method} {request.url} -> {response.status_code}: {detalhe}",
                request=request,
                response=response,
            )


    def get_page_by_title(self, chave_espaco: str, titulo: str) -> dict[str, Any] | None:
        response = self._client.get(
            f"{self._base}/content",
            params={
                "spaceKey": chave_espaco,
                "title": titulo,
                "expand": "body.storage,version,metadata.labels,ancestors,space",
            },
        )
        self._raise_for_status(response)
        results = response.json().get("results", [])
        return results[0] if results else None


    def get_page(self, page_id: str) -> dict[str, Any]:
        response = self._client.get(
            f"{self._base}/content/{page_id}",
            params={"expand": "body.storage,version,metadata.labels,ancestors,space"},
        )
        self._raise_for_status(response)
        return response.json()


    def create_page(self, *, chave_espaco: str, titulo: str,
                    body_storage: str, parent_id: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": "page",
            "title": titulo,
            "space": {"key": chave_espaco},
            "body": {"storage": {"value": body_storage, "representation": "storage"}},
        }
        if parent_id:
            payload["ancestors"] = [{"id": parent_id}]
        response = self._client.post(f"{self._base}/content", json=payload)
        self._raise_for_status(response)
        return response.json()


    def update_page(self, *, page_id: str, titulo: str, 
                    body_storage: str,  version_number: int, 
                    message: str = "Pipeline de atualização de documentação") -> dict[str, Any]:
        payload = {
            "id": page_id,
            "type": "page",
            "title": titulo,
            "version": {"number": version_number + 1, "message": message},
            "body": {"storage": {"value": body_storage, "representation": "storage"}},
        }
        response = self._client.put(f"{self._base}/content/{page_id}", json=payload)
        self._raise_for_status(response)
        return response.json()


    def delete_page(self, page_id: str) -> None:
        """Move a página para a lixeira do espaço (recuperável pelo Confluence)."""
        response = self._client.delete(f"{self._base}/content/{page_id}")
        self._raise_for_status(response)


    def list_spaces(self) -> list[dict[str, str]]:
        response = self._client.get(f"{self._base}/space", params={"limit": 250})
        self._raise_for_status(response)
        return [
            {"key": item.get("key", ""), "name": item.get("name", "")}
            for item in response.json().get("results", [])
        ]


    def create_space(self, *, key: str, name: str, description: str) -> dict[str, Any]:
        payload = {
            "key": key,
            "name": name,
            "description": {"plain": {"value": description, "representation": "plain"}},
        }
        response = self._client.post(f"{self._base}/space", json=payload)
        self._raise_for_status(response)
        data = response.json()
        return {"key": data.get("key", key), "name": data.get("name", name)}


    def add_labels(self, page_id: str, labels: list[str]) -> None:
        payload = [{"prefix": "global", "name": label} for label in labels]
        response = self._client.post(
            f"{self._base}/content/{page_id}/label",
            json=payload,
        )
        self._raise_for_status(response)


    def list_pages_in_space(self, chave_espaco: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        start = 0
        limit = 50

        while True:
            response = self._client.get(
                f"{self._base}/content/search",
                params={
                    "cql": f'space="{chave_espaco}" AND type=page',
                    "limit": limit,
                    "start": start,
                },
            )
            self._raise_for_status(response)
            data = response.json()
            batch = data.get("results", [])
            for item in batch:
                results.append(
                    {
                        "id": item["id"],
                        "title": item.get("title", ""),
                        "chave_espaco": chave_espaco,
                    }
                )
            if not batch or not data.get("_links", {}).get("next"):
                break
            start += len(batch)

        return results
