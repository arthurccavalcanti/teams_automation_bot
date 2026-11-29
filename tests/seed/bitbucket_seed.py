from __future__ import annotations

import base64
import logging
from typing import Any

import httpx

from teams_automation_bot.config import Settings
from tests.seed.mock_definitions import MockOpenPullRequest, MockProject, initial_repo_files, pr_branch_files

logger = logging.getLogger(__name__)


def commit_hash_from_src_response(response: httpx.Response) -> str | None:
    if response.content:
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict) and body.get("hash"):
            return str(body["hash"])
    location = response.headers.get("Location") or ""
    marker = "/commit/"
    if marker in location:
        return location.rstrip("/").rsplit("/", 1)[-1] or None
    return None


class BitbucketSeedClient:
    def __init__(self, settings: Settings) -> None:
        email = settings.bitbucket_email.strip()
        token = settings.bitbucket_token.strip()
        credentials = f"{email}:{token}"
        encoded = base64.b64encode(credentials.encode("utf-8")).decode("utf-8")
        self._workspace = settings.bitbucket_workspace
        self._client = httpx.Client(
            base_url="https://api.bitbucket.org/2.0",
            timeout=120.0,
            follow_redirects=True,
            headers={
                "Authorization": f"Basic {encoded}",
                "Accept": "application/json",
            },
        )

    def close(self) -> None:
        self._client.close()

    def ensure_repository(self, repo_slug: str, *, dry_run: bool = False) -> None:
        if self._repo_exists(repo_slug):
            logger.info("Repositório Bitbucket já existe: %s", repo_slug)
            return
        if dry_run:
            logger.info("[dry-run] Criaria repositório %s", repo_slug)
            return
        response = self._client.post(
            f"/repositories/{self._workspace}/{repo_slug}",
            json={"scm": "git", "is_private": True},
        )
        response.raise_for_status()
        logger.info("Repositório criado: %s", repo_slug)

    def seed_repository_content(
        self,
        project: MockProject,
        *,
        dry_run: bool = False,
        merge_pr: bool = True,
    ) -> dict[str, Any] | None:
        self.ensure_repository(project.repo_slug, dry_run=dry_run)
        if dry_run:
            logger.info("[dry-run] Commits e PR em %s", project.repo_slug)
            return None

        main_commit = self._branch_commit_hash(project.repo_slug, "main")
        if main_commit:
            logger.info("Branch main já existe em %s (%s)", project.repo_slug, main_commit[:12])
        else:
            main_commit = self._commit_files(
                project.repo_slug,
                branch="main",
                message="chore: seed mock repository",
                files=initial_repo_files(),
            )

        if not self._branch_commit_hash(project.repo_slug, project.pr_branch):
            self._commit_files(
                project.repo_slug,
                branch=project.pr_branch,
                message=f"feat: {project.pr_title}",
                files=pr_branch_files(project),
                parents=[main_commit],
            )

        pr = self._find_pull_request(project.repo_slug, project.pr_branch)
        if pr:
            pr_id = pr["id"]
            logger.info(
                "PR #%s já existe em %s (%s)",
                pr_id,
                project.repo_slug,
                pr.get("state"),
            )
        else:
            pr = self._create_pull_request(
                project.repo_slug,
                title=project.pr_title,
                source_branch=project.pr_branch,
                destination_branch="main",
            )
            pr_id = pr["id"]
            logger.info("PR #%s aberto em %s", pr_id, project.repo_slug)

        if merge_pr and str(pr.get("state", "OPEN")).upper() != "MERGED":
            self._merge_pull_request(project.repo_slug, pr_id)
            logger.info("PR #%s mergeado em %s", pr_id, project.repo_slug)
        return {"id": pr_id, "repo": project.repo_slug, "branch": project.pr_branch}

    def seed_open_pull_request(
        self,
        open_pr: MockOpenPullRequest,
        *,
        dry_run: bool = False,
    ) -> dict[str, Any] | None:
        """Garante um PR aberto (idempotente). Nunca mergeia."""
        if dry_run:
            logger.info("[dry-run] PR aberto %s em %s", open_pr.branch, open_pr.repo_slug)
            return None

        main_commit = self._branch_commit_hash(open_pr.repo_slug, "main")
        if not main_commit:
            logger.warning(
                "Branch main não encontrada em %s; rode o seed dos repositórios antes.",
                open_pr.repo_slug,
            )
            return None

        if not self._branch_commit_hash(open_pr.repo_slug, open_pr.branch):
            self._commit_files(
                open_pr.repo_slug,
                branch=open_pr.branch,
                message=f"feat: {open_pr.title}",
                files=dict(open_pr.files),
                parents=[main_commit],
            )

        pr = self._find_pull_request(open_pr.repo_slug, open_pr.branch)
        if pr:
            logger.info(
                "PR #%s já existe em %s (%s)", pr["id"], open_pr.repo_slug, pr.get("state")
            )
        else:
            pr = self._create_pull_request(
                open_pr.repo_slug,
                title=open_pr.title,
                source_branch=open_pr.branch,
                destination_branch="main",
            )
            logger.info("PR #%s aberto em %s (mantido aberto)", pr["id"], open_pr.repo_slug)
        return {"id": pr["id"], "repo": open_pr.repo_slug, "branch": open_pr.branch,
                "state": pr.get("state")}

    def _repo_exists(self, repo_slug: str) -> bool:
        response = self._client.get(f"/repositories/{self._workspace}/{repo_slug}")
        return response.status_code == 200

    def _commit_files(
        self,
        repo_slug: str,
        *,
        branch: str,
        message: str,
        files: dict[str, str],
        parents: list[str] | None = None,
    ) -> str:
        data: dict[str, Any] = {"message": message, "branch": branch}
        if parents:
            data["parents"] = parents
        for path, content in files.items():
            data[path] = content

        response = self._client.post(
            f"/repositories/{self._workspace}/{repo_slug}/src",
            data=data,
        )
        response.raise_for_status()
        commit_hash = commit_hash_from_src_response(response)
        if not commit_hash:
            raise RuntimeError(f"Commit sem hash em {repo_slug}@{branch}")
        return commit_hash

    def _branch_commit_hash(self, repo_slug: str, branch: str) -> str | None:
        response = self._client.get(
            f"/repositories/{self._workspace}/{repo_slug}/refs/branches/{branch}"
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return (response.json().get("target") or {}).get("hash")

    def _find_pull_request(self, repo_slug: str, source_branch: str) -> dict[str, Any] | None:
        for state in ("OPEN", "MERGED"):
            response = self._client.get(
                f"/repositories/{self._workspace}/{repo_slug}/pullrequests",
                params={
                    "q": f'source.branch.name="{source_branch}"',
                    "state": state,
                },
            )
            response.raise_for_status()
            values = response.json().get("values") or []
            if values:
                return values[0]
        return None

    def _create_pull_request(
        self,
        repo_slug: str,
        *,
        title: str,
        source_branch: str,
        destination_branch: str,
    ) -> dict[str, Any]:
        response = self._client.post(
            f"/repositories/{self._workspace}/{repo_slug}/pullrequests",
            json={
                "title": title,
                "source": {"branch": {"name": source_branch}},
                "destination": {"branch": {"name": destination_branch}},
            },
        )
        response.raise_for_status()
        return response.json()

    def _merge_pull_request(self, repo_slug: str, pr_id: int) -> None:
        response = self._client.post(
            f"/repositories/{self._workspace}/{repo_slug}/pullrequests/{pr_id}/merge",
        )
        response.raise_for_status()
