from __future__ import annotations
from typing import Any
import base64
import httpx

from teams_automation_bot.config import Settings
from models.bitbucket import ChangedPath, MergedPullRequest, MudancasGit


class BitbucketClient:

    def __init__(self, settings: Settings) -> None:
        email = settings.bitbucket_email.strip()
        token = settings.bitbucket_token.strip()
        credentials = f"{email}:{token}"
        encoded_credentials = base64.b64encode(credentials.encode("utf-8")).decode("utf-8")
        
        self._client = httpx.Client(
            base_url="https://api.bitbucket.org/2.0",
            timeout=60.0,
            follow_redirects=True,
            headers={
                "Authorization": f"Basic {encoded_credentials}",
                "Accept": "application/json"
            }
        )
        self._workspace = settings.bitbucket_workspace

    def close(self) -> None:
        self._client.close()


    def build_mudancas_git(self, pull_request: MergedPullRequest | None = None, ) -> MudancasGit | None:
        changed_paths = self.get_pr_changed_paths(pull_request.repo, pull_request.id)
        diff_unificado = self.get_pr_diff(pull_request.repo, pull_request.id)

        return MudancasGit(
            pr=pull_request,
            changed_paths=changed_paths,
            diff_unificado=diff_unificado,
            repo_url=f"https://bitbucket.org/{self._workspace}/{pull_request.repo}",
        )


    def get_pr_changed_paths(self, repo_slug: str, pr_id: int) -> list[ChangedPath]:
        response = self._client.get(
            f"/repositories/{self._workspace}/{repo_slug}/pullrequests/{pr_id}/diffstat"
        )
        response.raise_for_status()
        paths: list[ChangedPath] = []
        for item in response.json().get("values", []):
            changed_path = ChangedPath(
                old_path=(item.get("old") or {}).get("path"),
                new_path=(item.get("new") or {}).get("path"),
                type=item.get("type"),
            )
            paths.append(changed_path)
        return paths


    def get_pr_diff(self, repo_slug: str, pr_id: int) -> str:
        response = self._client.get(
            f"/repositories/{self._workspace}/{repo_slug}/pullrequests/{pr_id}/diff",
            params={'ignore_whitespace': 'true', 'context': 5, 'topic': 'true'}
        )
        response.raise_for_status()
        return response.text

    def get_all_repo_slugs(self) -> list[str]:
        slugs = []
        # Bitbucket usa URLS absolutas para paginação
        url = f"https://api.bitbucket.org/2.0/repositories/{self._workspace}"
        
        while url:
            response = self._client.get(url)
            response.raise_for_status()
            data = response.json()
            
            for repo in data.get("values", []):
                slugs.append(repo["slug"])
                
            url = data.get("next")
            
        return slugs

    def get_open_prs_by_account_id(self, account_id: str) -> list[dict[str, Any]]:
        repos = self.get_all_repo_slugs()
        user_prs = []

        for slug in repos:
            url = f"/repositories/{self._workspace}/{slug}/pullrequests"
            params = {
                "q": f'state="OPEN" AND author.account_id="{account_id}"'
            }
            
            response = self._client.get(url, params=params)
            if response.status_code == 200:
                data = response.json()
                user_prs.extend(data.get("values", []))
                
        return user_prs