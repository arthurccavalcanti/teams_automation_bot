from __future__ import annotations
import logging

from botbuilder.core import TurnContext
from teams_automation_bot.config import Settings
from clients.jira import JiraClient
from clients.bitbucket import BitbucketClient

from persistence.sqlite import get_conversation_store

logger = logging.getLogger(__name__)

# TODO: Validar email para evitar SQL injection na consulta ao Jira

async def get_active_jira_tickets(email: str, turn_context: TurnContext, settings: Settings):
        
    jira = JiraClient(settings)
    try:        
        issues = jira.get_active_tickets_by_email(email)
    except Exception as exc:
        logger.info("Erro ao buscar tickets do Jira. Tentanto via account_id %s", exc)
        try:
            sql = get_conversation_store()
            account_id = sql.get_atlassian_account_id(email)
            if not account_id:
                account_id = jira.get_account_id_by_email(email)
                if not account_id:
                    await turn_context.send_activity("Não foi possível encontrar sua conta Atlassian vinculada a este email.")
                    return
                sql.set_atlassian_account_id(email, account_id)
                
            issues = jira.get_active_tickets_by_account_id(account_id)
        except Exception as ex:
            logger.exception("Erro ao buscar account_id: %s", ex)
            await turn_context.send_activity("Ocorreu um erro ao buscar seus tickets no Jira. Verifique se seu email do Teams é o mesmo do Jira.")
            return
    finally:
        jira.close()

    if not issues:
        await turn_context.send_activity("Você não possui tickets ativos no momento.")
        return

    response_text = "**Seus tickets ativos:**\n\n"
    
    for issue in issues:
        key = issue.get("key")
        fields = issue.get("fields", {})
        summary = fields.get("summary", "Sem título")
        status = fields.get("status", {}).get("name", "Desconhecido")
        
        ticket_url = f"{settings.atlassian_base_url}/browse/{key}"
        response_text += f"• [{key}]({ticket_url}) - {summary} *(Status: {status})*\n\n"

    await turn_context.send_activity(response_text)
    return


async def get_open_prs_by_account_id(email: str, turn_context: TurnContext, settings: Settings):
    jira = JiraClient(settings)
    bitbucket = BitbucketClient(settings)
    
    try:
        account_id = jira.get_account_id_by_email(email)
        if not account_id:
            await turn_context.send_activity("Não foi possível encontrar sua conta Atlassian vinculada a este email.")
            return
        
        prs = bitbucket.get_open_prs_by_account_id(account_id)
        
    except Exception as exc:
        logger.exception("Erro ao buscar PRs: %s", exc)
        await turn_context.send_activity("Ocorreu um erro ao buscar seus Pull Requests.")
        return
    finally:
        jira.close()
        bitbucket.close()

    if not prs:
        await turn_context.send_activity("Você não possui Pull Requests abertos no momento.")
        return

    response_text = "**Seus Pull Requests abertos:**\n\n"
    
    for pr in prs:
        title = pr.get("title", "Sem título")
        repo_name = pr.get("destination", {}).get("repository", {}).get("name", "Repositório Desconhecido")
        link = pr.get("links", {}).get("html", {}).get("href", "")
        
        response_text += f"• **[{repo_name}]** [{title}]({link})\n\n"

    await turn_context.send_activity(response_text)
    return