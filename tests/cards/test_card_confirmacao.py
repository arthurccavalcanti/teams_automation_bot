import json

from bot_cards.documentation_pipeline_cards import construir_card_confirmacao_pipeline
from models.bitbucket import MergedPullRequest
from models.docs_pipeline import PipelineRun, PipelineStatus
from models.jira import JiraTicket

EMAIL="a@example.com"

def test_card_confirmacao_lists_repos():
    pr = MergedPullRequest(id=1, titulo="MOCK-1 upload test", autor="a",
                           branch_origem="MOCK-1-upload-test", branch_destino="main",
                           repo="repo-mock-1")
    ticket = JiraTicket(
        issue_id="1", issue_key="SCRUM-5", issue_url="https://x/browse/SCRUM-5",
        summary="s", description="", status="Done", priority="Medium",
        reporter_email=EMAIL, assignee_email=EMAIL,
        project_key="SCRUM", updated_by=EMAIL, pull_requests=[pr],
    )
    run = PipelineRun(run_id="r1", status=PipelineStatus.RECEIVED, jira_ticket=ticket)
    card = construir_card_confirmacao_pipeline(run)
    assert "repo-mock-1" in json.dumps(card, ensure_ascii=False)