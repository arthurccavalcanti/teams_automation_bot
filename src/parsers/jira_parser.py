from __future__ import annotations
import logging

from typing import Any
from fastapi import HTTPException

from models.jira import JiraTicket
from models.bitbucket import MergedPullRequest
from teams_automation_bot.email_alias import resolve_email_alias


logger = logging.getLogger(__name__)

def validate_jira_webook_payload(payload: dict[str, Any]) -> JiraTicket:

    if not payload.get("issue_key") or not payload.get("issue_id") or not payload.get("issue_url"):
        logger.error("Sem chave, ID ou URL do ticket")
        raise HTTPException(status_code=400, detail="Sem chave, ID ou URL do ticket")
   
    if not payload.get("assignee_email") and not payload.get("reporter_email"):
        msg = f"Sem email de responsável ou relator. Pulando execução. Jira ticket: {payload.get("issue_key")}"
        logger.error(msg)
        raise HTTPException(status_code=400, detail=msg)

    merged_pull_requests = parse_jira_pull_requests(payload.get("pullRequests") or [])

    return JiraTicket(
        issue_id=str(payload.get("issue_id")),
        issue_key=str(payload.get("issue_key")),
        issue_url=str(payload.get("issue_url")),
        summary=str(payload.get("summary") or ""),
        description=payload.get("description") or "",
        status=str(payload.get("status") or ""),
        priority=str(payload.get("priority") or ""),
        reporter_email=resolve_email_alias(str(payload.get("reporter_email") or "")) or "",
        assignee_email=resolve_email_alias(str(payload.get("assignee_email") or "")) or "",
        project_key=str(payload.get("project_key") or ""),
        updated_by=str(payload.get("updated_by") or ""),
        pull_requests=merged_pull_requests,
    )


def parse_jira_pull_requests(pull_requests: list[dict[str, Any]] | None) -> list[MergedPullRequest]:
    prs: list[MergedPullRequest] = []
    for item in pull_requests or []:
        status = str(item.get("status", "")).upper()
        if not status or status != "MERGED":
            logger.info(f"PR não mergeada: {status}. Pulando PR: {item.get('id')}")
            continue

        pr_id = item.get("id")
        if pr_id is None:
            continue
        try:
            pr_id_int = int(str(pr_id).replace("#", ""))
        except ValueError:
            logger.error(f"ID do PR inválido: {pr_id}")
            continue
        
        
        destination = item.get("destination", "")
        if destination == "" or destination not in ["main", "master"]:
            logger.info(f"Branch de destino inválida: {destination}. Pulando PR: {pr_id_int}")
            continue

        try:
            repo = str(item.get("repo")).strip()
            source = str(item.get("source")).strip()
            author = str(item.get("author")).strip()
            title = str(item.get("title")).strip()
            if not repo or not source or not author or not title:
                raise ValueError("PR inválido")
        except ValueError:
            logger.error(f"PR inválido: {item.get('id')}")
            continue


        prs.append(
            MergedPullRequest(
                id=pr_id_int,
                titulo=title,
                autor=author,
                branch_origem=source,
                branch_destino=destination,
                repo=repo,
            )
        )
    return prs