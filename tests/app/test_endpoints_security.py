import jwt
import pytest
from fastapi.testclient import TestClient
from passlib.context import CryptContext

import teams_automation_bot.endpoints as endpoints
from teams_automation_bot.app import app
from teams_automation_bot.auth import create_access_token
from persistence.sqlite import SQLiteConversationStore, get_conversation_store

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")


@pytest.fixture
def store(monkeypatch):
    s = SQLiteConversationStore(in_memory=True)
    s.create_user(username="root-test@example.com", hashed_password=_pwd.hash("password123"), is_admin=True)
    s.create_user(username="alice@example.com", hashed_password=_pwd.hash("password123"), is_admin=False)
    s.create_user(username="bob@example.com", hashed_password=_pwd.hash("password123"), is_admin=False)
    app.dependency_overrides[get_conversation_store] = lambda: s
    monkeypatch.setattr(endpoints, "conversation_store", s)
    yield s
    app.dependency_overrides.clear()


@pytest.fixture
def client(store):
    return TestClient(app)


def _auth(username):
    return {"Authorization": f"Bearer {create_access_token({'sub': username})}"}


def test_register_requires_admin(client):
    body = {"username": "new@example.com", "password": "password123"}
    assert client.post("/register", json=body).status_code == 401
    assert client.post("/register", json=body, headers=_auth("alice@example.com")).status_code == 403
    r = client.post("/register", json=body, headers=_auth("root-test@example.com"))
    assert r.status_code == 200
    assert r.json()["username"] == "new@example.com"


def test_usage_requires_admin_or_same_user(client):
    url = "/users/alice@example.com/usage/2026-11"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=_auth("bob@example.com")).status_code == 403
    assert client.get(url, headers=_auth("alice@example.com")).status_code == 200
    assert client.get(url, headers=_auth("root-test@example.com")).status_code == 200


class _Adapter:
    def __init__(self, exc):
        self.exc = exc

    async def process_activity(self, activity, auth_header, logic):
        raise self.exc


_ACTIVITY = {"type": "message", "text": "oi", "channelId": "msteams",
             "serviceUrl": "https://smba.trafficmanager.net/amer/",
             "from": {"id": "u"}, "conversation": {"id": "c"}, "recipient": {"id": "b"}}


@pytest.mark.parametrize("exc", [
    PermissionError("Required Authorization token was not supplied"),
    jwt.DecodeError("Invalid token"),
])
def test_api_messages_auth_failure_returns_401(client, monkeypatch, exc):
    monkeypatch.setattr(endpoints, "get_bot_adapter", lambda: _Adapter(exc))
    r = client.post("/api/messages", json=_ACTIVITY, headers={"Authorization": "Bearer abc"})
    assert r.status_code == 401


def test_api_messages_other_errors_still_500(client, monkeypatch):
    monkeypatch.setattr(endpoints, "get_bot_adapter", lambda: _Adapter(RuntimeError("boom")))
    assert client.post("/api/messages", json=_ACTIVITY).status_code == 500


