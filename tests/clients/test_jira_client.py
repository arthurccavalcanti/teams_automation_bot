from types import SimpleNamespace
from unittest.mock import MagicMock

from clients.jira import JiraClient

EMAIL="a@b.c"
TOKEN="t"
URL="https://example.atlassian.net"

def _client() -> JiraClient:
    settings = SimpleNamespace(
        atlassian_base_url=URL,
        atlassian_email=EMAIL,
        atlassian_api_token=TOKEN,
    )
    jira = JiraClient(settings)
    jira._client = MagicMock()
    return jira


def test_get_active_tickets_by_email_uses_search_jql():
    jira = _client()
    response = MagicMock()
    response.json.return_value = {"issues": [{"key": "DEMO-1"}]}
    jira._client.post.return_value = response

    issues = jira.get_active_tickets_by_email(EMAIL)

    url = jira._client.post.call_args[0][0]
    assert url == f"{URL}/rest/api/3/search/jql"
    assert issues == [{"key": "DEMO-1"}]


def test_get_active_tickets_by_account_id_uses_search_jql():
    jira = _client()
    response = MagicMock()
    response.json.return_value = {"issues": []}
    jira._client.post.return_value = response

    jira.get_active_tickets_by_account_id("acc-1")

    url = jira._client.post.call_args[0][0]
    assert url.endswith("/search/jql")
