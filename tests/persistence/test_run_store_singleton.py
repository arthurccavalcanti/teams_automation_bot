import threading

import persistence.redis_store as redis_store
from teams_automation_bot.config import get_settings
from models.docs_pipeline import PipelineRun, PipelineStatus
from models.jira import JiraTicket
from persistence.sqlite import SQLiteConversationStore


def _ticket() -> JiraTicket:
    return JiraTicket(
        issue_id="1", issue_key="TST-1", issue_url="https://jira.example/TST-1",
        summary="test", description="", status="Done", priority="Medium",
        reporter_email="a@example.com", assignee_email="a@example.com",
        project_key="TST", updated_by="a@example.com", pull_requests=[],
    )


def test_in_memory_run_store_is_shared(monkeypatch):
    monkeypatch.setenv("USE_IN_MEMORY_RUN_STORE", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(redis_store, "_in_memory_run_store", None)
    try:
        first = redis_store.get_run_store()
        second = redis_store.get_run_store()
        assert first is second
        first.save(PipelineRun(run_id="r1", status=PipelineStatus.RECEIVED, jira_ticket=_ticket()))
        assert second.get("r1") is not None
        assert [r.run_id for r in redis_store.get_run_store().list_runs()] == ["r1"]
    finally:
        get_settings.cache_clear()


def test_in_memory_sqlite_store_usable_from_other_thread():
    store = SQLiteConversationStore(in_memory=True)
    errors = []

    def worker():
        try:
            store.list_users()
        except Exception as exc:  # pragma: no cover - only on failure
            errors.append(exc)

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert errors == []
