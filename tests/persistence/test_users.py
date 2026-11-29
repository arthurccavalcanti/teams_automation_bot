import os

from passlib.context import CryptContext

from persistence.sqlite import SQLiteConversationStore


def test_set_admin_requires_credentials():
    store = SQLiteConversationStore(in_memory=True)
    store.conn.execute(
        "INSERT INTO user_references (email, username, hashed_password, is_admin) "
        "VALUES (?, ?, NULL, 0)",
        ("teams@example.com", None),
    )
    store.conn.commit()
    try:
        store.set_admin("teams@example.com", True)
        raised = False
    except ValueError as exc:
        raised = True
        assert "senha" in str(exc).lower() or "administrador" in str(exc).lower()
    assert raised

    pwd = CryptContext(schemes=["bcrypt"], deprecated="auto").hash("password123")
    store.conn.execute(
        "UPDATE user_references SET username = ?, hashed_password = ? WHERE email = ?",
        ("admin", pwd, "teams@example.com"),
    )
    store.conn.commit()
    store.set_admin("teams@example.com", True)


def test_seed_admin_idempotent(monkeypatch):
    monkeypatch.setenv("FIRST_ADMIN_EMAIL", "seed@example.com")
    monkeypatch.setenv("FIRST_ADMIN_PASSWORD", "password123")
    from teams_automation_bot.config import get_settings

    get_settings.cache_clear()
    store = SQLiteConversationStore(in_memory=True)
    store._seed_first_admin()
    count = store.conn.execute(
        "SELECT COUNT(*) FROM user_references WHERE email = ?",
        ("seed@example.com",),
    ).fetchone()[0]
    assert count == 1
