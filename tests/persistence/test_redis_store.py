from models.docs_pipeline import PipelineRun, PipelineStatus
from models.jira import JiraTicket
from persistence.redis_store import RedisRunStore


class FakeRedis:
    def __init__(self):
        self.last_ex = None
        self._data = {}

    def set(self, key, value, ex=None):
        self.last_ex = ex
        self._data[key] = value

    def get(self, key):
        return self._data.get(key)

    def keys(self, pattern):
        prefix = pattern.replace("*", "")
        return [k for k in self._data if k.startswith(prefix)]


def test_redis_save_sets_ttl():
    client = FakeRedis()
    store = RedisRunStore(client, ttl_seconds=15552000)
    ticket = JiraTicket(
        issue_id="1",
        issue_key="TST-1",
        issue_url="https://jira.example/TST-1",
        summary="test",
        description="",
        status="Done",
        priority="Medium",
        reporter_email="a@example.com",
        assignee_email="a@example.com",
        project_key="TST",
        updated_by="a@example.com",
        pull_requests=[],
    )
    run = PipelineRun(run_id="r1", status=PipelineStatus.RECEIVED, jira_ticket=ticket)
    store.save(run)
    assert client.last_ex == 15552000
