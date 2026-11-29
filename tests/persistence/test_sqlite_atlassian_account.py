from persistence.sqlite import SQLiteConversationStore


def test_get_atlassian_account_id_accepts_email_string():
    store = SQLiteConversationStore(in_memory=True)
    store.conn.execute(
        "INSERT INTO user_references (email, atlassian_account_id) VALUES (?, ?)",
        ("user@example.com", "acc-1"),
    )
    store.conn.commit()

    assert store.get_atlassian_account_id("user@example.com") == "acc-1"


def test_set_and_get_atlassian_account_id():
    store = SQLiteConversationStore(in_memory=True)
    store.conn.execute(
        "INSERT INTO user_references (email) VALUES (?)",
        ("user@example.com",),
    )
    store.conn.commit()

    store.set_atlassian_account_id("User@example.com", "acc-9")
    assert store.get_atlassian_account_id("user@example.com") == "acc-9"
