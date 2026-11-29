import json

import httpx

from tests.seed.bitbucket_seed import BitbucketSeedClient
from tests.seed.jira_seed import JiraSeed
from tests.seed.mock_definitions import (
    MOCK_JIRA_ISSUES,
    MOCK_JIRA_LABEL,
    MOCK_OPEN_PULL_REQUESTS,
)


class _Settings:
    bitbucket_email = "me@example.com"
    bitbucket_token = "tok-secret"
    bitbucket_workspace = "ws"


def test_bitbucket_seed_client_does_not_print_credentials(capsys):
    BitbucketSeedClient(_Settings()).close()
    out = capsys.readouterr()
    assert "tok-secret" not in out.out + out.err


def _bitbucket_with(handler):
    client = BitbucketSeedClient(_Settings())
    client._client = httpx.Client(base_url="https://api.bitbucket.org/2.0",
                                  transport=httpx.MockTransport(handler))
    return client


def test_open_pr_created_and_never_merged():
    calls = []
    open_pr = MOCK_OPEN_PULL_REQUESTS[0]

    def handler(request):
        calls.append((request.method, request.url.path))
        path = request.url.path
        if path.endswith("/refs/branches/main"):
            return httpx.Response(200, json={"target": {"hash": "main123"}})
        if path.endswith(f"/refs/branches/{open_pr.branch}"):
            return httpx.Response(404)
        if path.endswith("/src"):
            return httpx.Response(201, headers={"Location": ".../commit/abc999"})
        if path.endswith("/pullrequests") and request.method == "GET":
            return httpx.Response(200, json={"values": []})
        if path.endswith("/pullrequests") and request.method == "POST":
            return httpx.Response(201, json={"id": 3, "state": "OPEN"})
        raise AssertionError(f"unexpected {request.method} {path}")

    result = _bitbucket_with(handler).seed_open_pull_request(open_pr)
    assert result["id"] == 3 and result["state"] == "OPEN"
    assert not any(p.endswith("/merge") for _, p in calls)


def test_open_pr_idempotent_when_exists():
    open_pr = MOCK_OPEN_PULL_REQUESTS[0]

    def handler(request):
        path = request.url.path
        if "/refs/branches/" in path:
            return httpx.Response(200, json={"target": {"hash": "h"}})
        if path.endswith("/pullrequests") and request.method == "GET":
            return httpx.Response(200, json={"values": [{"id": 3, "state": "OPEN"}]})
        raise AssertionError(f"unexpected {request.method} {path}")

    assert _bitbucket_with(handler).seed_open_pull_request(open_pr)["id"] == 3


def test_jira_seed_creates_only_missing_issues_assigned_to_token_account():
    created = []
    existing_summary = MOCK_JIRA_ISSUES[0].summary

    def handler(request):
        path = request.url.path
        if path.endswith("/myself"):
            return httpx.Response(200, json={"accountId": "acc-1"})
        if path.endswith("/search/jql"):
            body = json.loads(request.content)
            assert MOCK_JIRA_LABEL in body["jql"] and '"SCRUM"' in body["jql"]
            return httpx.Response(200, json={"issues": [
                {"key": "SCRUM-1", "fields": {"summary": existing_summary}}]})
        if path.endswith("/issue") and request.method == "POST":
            fields = json.loads(request.content)["fields"]
            created.append(fields)
            return httpx.Response(201, json={"key": "SCRUM-2"})
        raise AssertionError(f"unexpected {request.method} {path}")

    client = httpx.Client(base_url="https://x.atlassian.net/rest/api/3",
                          transport=httpx.MockTransport(handler))
    keys = JiraSeed(settings=None, project_key="SCRUM", client=client).run(MOCK_JIRA_ISSUES)
    assert keys == ["SCRUM-1", "SCRUM-2"]
    assert len(created) == 1
    assert created[0]["assignee"] == {"id": "acc-1"}
    assert created[0]["labels"] == [MOCK_JIRA_LABEL]
    assert created[0]["project"] == {"key": "SCRUM"}
