import logging
import sqlite3
import json
import datetime
from botbuilder.schema import ConversationReference

from teams_automation_bot.config import get_settings


# Uso de tokens sem email identificado vai para uma categoria compartilhada com o mesmo o limite mensal
UNKNOWN_USAGE_EMAIL = "__usuario_desconhecido__"


def _usage_key(email: str | None) -> str:
    key = (email or "").strip().lower()
    if not key:
        logging.getLogger(__name__).warning("Uso de tokens sem email identificado; usando %s", UNKNOWN_USAGE_EMAIL)
        return UNKNOWN_USAGE_EMAIL
    return key

class SQLiteConversationStore:

    def __init__(self, db_path: str = "pipeline_bot.db", in_memory: bool = False):
        if in_memory:
            self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        else:
            self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._create_tables()

    def _create_tables(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS user_references (
                email TEXT PRIMARY KEY,
                user_principal_name TEXT,
                reference_json TEXT,
                is_cadastrado_pipeline BOOLEAN DEFAULT 0,
                is_admin BOOLEAN DEFAULT 0,
                username TEXT,
                hashed_password TEXT,
                atlassian_account_id TEXT
            )
        """)
        self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_references_username "
            "ON user_references(username) WHERE username IS NOT NULL"
        )
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS user_token_usage (
                email TEXT,
                billing_month TEXT, -- Formato: YYYY-MM
                prompt_tokens INTEGER DEFAULT 0,
                completion_tokens INTEGER DEFAULT 0,
                total_tokens INTEGER DEFAULT 0,
                PRIMARY KEY (email, billing_month),
                FOREIGN KEY (email) REFERENCES user_references(email)
            )
        """)
        self.conn.commit()
        self._seed_first_admin()

    def _seed_first_admin(self) -> None:
        settings = get_settings()
        email = (settings.first_admin_email or "").strip().lower()
        password = settings.first_admin_password
        if not email or not password:
            return
        cursor = self.conn.execute(
            "SELECT 1 FROM user_references WHERE email = ?",
            (email,),
        )
        if cursor.fetchone():
            return
        from passlib.context import CryptContext

        hashed = CryptContext(schemes=["bcrypt"], deprecated="auto").hash(password)
        self.create_user(username=email, hashed_password=hashed, is_admin=True)


    def save_reference(self, email: str, user_principal_name: str,
                       reference: ConversationReference,
                       is_cadastrado_pipeline: bool = False) -> None:
        ref_dict = reference.serialize()
        self.conn.execute("""
            INSERT INTO user_references (email, user_principal_name, reference_json, is_cadastrado_pipeline)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(email) DO UPDATE SET
                user_principal_name=excluded.user_principal_name,
                reference_json=excluded.reference_json
        """, (email.lower(), user_principal_name.lower(), json.dumps(ref_dict), is_cadastrado_pipeline))
        self.conn.commit()

    def get_reference(self, email: str) -> ConversationReference | None:
        cursor = self.conn.execute(
            "SELECT reference_json FROM user_references WHERE email = ?",
            (email.lower(),)
        )
        row = cursor.fetchone()
        if row and row[0]:
            return ConversationReference().deserialize(json.loads(row[0]))
        return None


    def is_cadastrado_pipeline(self, reference: ConversationReference | None = None,
                               email: str | None = None) -> bool:
        if email:
            cursor = self.conn.execute(
                "SELECT is_cadastrado_pipeline FROM user_references WHERE email = ?",
                (email.lower(),)
            )
            row = cursor.fetchone()
            return bool(row[0]) if row else False

        if not reference:
            return False

        cursor = self.conn.execute(
            "SELECT is_cadastrado_pipeline FROM user_references WHERE reference_json = ?",
            (json.dumps(reference.serialize()),)
        )
        row = cursor.fetchone()
        return bool(row[0]) if row else False

    def set_cadastrado_pipeline(self, reference: ConversationReference, is_cadastrado: bool) -> None:
        self.conn.execute(
            "UPDATE user_references SET is_cadastrado_pipeline = ? WHERE reference_json = ?",
            (is_cadastrado, json.dumps(reference.serialize()))
        )
        self.conn.commit()

    def set_cadastrado_pipeline_por_email(self, email: str, is_cadastrado: bool) -> None:
        self.conn.execute(
            "UPDATE user_references SET is_cadastrado_pipeline = ? WHERE email = ?",
            (int(is_cadastrado), email.lower())
        )
        self.conn.commit()


    def set_admin(self, email: str, is_admin: bool) -> None:
        key = email.lower()
        cursor = self.conn.execute(
            "SELECT email, username, hashed_password FROM user_references "
            "WHERE email = ? OR username = ?",
            (key, key),
        )
        row = cursor.fetchone()
        if not row:
            raise ValueError(f"Usuário não encontrado: {email}")
        if is_admin and (not row[1] or not row[2]):
            raise ValueError(
                "Usuário precisa de username e senha cadastrados para ser administrador"
            )
        self.conn.execute(
            "UPDATE user_references SET is_admin = ? WHERE email = ?",
            (int(is_admin), row[0]),
        )
        self.conn.commit()

    def is_admin(self, email: str | None) -> bool:
        if not email:
            return False
        cursor = self.conn.execute(
            "SELECT is_admin FROM user_references WHERE email = ? OR username = ?",
            (email.lower(), email.lower())
        )
        row = cursor.fetchone()
        return bool(row[0]) if row else False


    def get_user_by_username(self, username: str) -> dict | None:
        cursor = self.conn.execute(
            "SELECT username, hashed_password, is_admin FROM user_references WHERE username = ?",
            (username.lower(),)
        )
        row = cursor.fetchone()
        if row and row[0] and row[1]:
            return {
                "username": row[0],
                "hashed_password": row[1],
                "is_admin": bool(row[2]),
            }
        return None

    def get_user_public(self, username: str) -> dict | None:
        cursor = self.conn.execute(
            "SELECT email, username, is_admin FROM user_references WHERE username = ?",
            (username.lower(),),
        )
        row = cursor.fetchone()
        if not row or not row[1]:
            return None
        return {"email": row[0], "username": row[1], "is_admin": bool(row[2])}

    def list_users(self) -> list[dict]:
        cursor = self.conn.execute(
            "SELECT email, username, is_admin FROM user_references "
            "WHERE username IS NOT NULL ORDER BY username"
        )
        return [
            {"email": row[0], "username": row[1], "is_admin": bool(row[2])}
            for row in cursor.fetchall()
        ]

    def create_user(self, username: str, hashed_password: str, is_admin: bool = False) -> None:
        normalized = username.lower()
        self.conn.execute("""
            INSERT INTO user_references (email, username, hashed_password, is_admin)
            VALUES (?, ?, ?, ?)
        """, (normalized, normalized, hashed_password, int(is_admin)))
        self.conn.commit()

    def update_user(
        self,
        username: str,
        *,
        new_username: str | None = None,
        is_admin: bool | None = None,
    ) -> None:
        user = self.get_user_public(username)
        if not user:
            raise ValueError(f"Usuário não encontrado: {username}")
        if is_admin is True and not self.get_user_by_username(username):
            raise ValueError(
                "Usuário precisa de username e senha cadastrados para ser administrador"
            )
        if new_username is not None:
            normalized = new_username.lower()
            self.conn.execute(
                "UPDATE user_references SET username = ?, email = ? WHERE username = ?",
                (normalized, normalized, username.lower()),
            )
            username = normalized
        if is_admin is not None:
            self.conn.execute(
                "UPDATE user_references SET is_admin = ? WHERE username = ?",
                (int(is_admin), username.lower()),
            )
        self.conn.commit()

    def reset_password(self, username: str, hashed_password: str) -> None:
        cursor = self.conn.execute(
            "UPDATE user_references SET hashed_password = ? WHERE username = ?",
            (hashed_password, username.lower()),
        )
        self.conn.commit()
        if cursor.rowcount == 0:
            raise ValueError(f"Usuário não encontrado: {username}")

    def delete_user(self, username: str) -> None:
        cursor = self.conn.execute(
            "DELETE FROM user_references WHERE username = ?",
            (username.lower(),),
        )
        self.conn.commit()
        if cursor.rowcount == 0:
            raise ValueError(f"Usuário não encontrado: {username}")


    def record_token_usage(self, email: str | None, prompt_tokens: int, completion_tokens: int):
        billing_month = datetime.date.today().strftime("%Y-%m")
        total_tokens = prompt_tokens + completion_tokens
        key = _usage_key(email)

        self.conn.execute("""
            INSERT INTO user_token_usage (email, billing_month, prompt_tokens, completion_tokens, total_tokens)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(email, billing_month) DO UPDATE SET
                prompt_tokens = prompt_tokens + excluded.prompt_tokens,
                completion_tokens = completion_tokens + excluded.completion_tokens,
                total_tokens = total_tokens + excluded.total_tokens
        """, (key, billing_month, prompt_tokens, completion_tokens, total_tokens))
        self.conn.commit()

    def get_monthly_token_usage(self, email: str | None, billing_month: str) -> dict:
        cursor = self.conn.execute(
            "SELECT prompt_tokens, completion_tokens, total_tokens "
            "FROM user_token_usage WHERE email = ? AND billing_month = ?",
            (_usage_key(email), billing_month)
        )
        row = cursor.fetchone()
        if row:
            return {"prompt_tokens": row[0], "completion_tokens": row[1], "total_tokens": row[2]}
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    def check_threshold(self, email: str | None,  billing_month: str, threshold: int) -> dict:
        usage = self.get_monthly_token_usage(email, billing_month)
        total_used = usage["total_tokens"]

        return {
            "email": email,
            "billing_month": billing_month,
            "total_tokens_used": total_used,
            "threshold": threshold,
            "exceeded": total_used > threshold,
            "remaining_tokens": max(0, threshold - total_used)
        }


    def set_atlassian_account_id(self, email: str, atlassian_account_id: str) -> None:
        self.conn.execute("UPDATE user_references SET atlassian_account_id = ? WHERE email = ?",
                          (atlassian_account_id, email.lower()))
        self.conn.commit()

    def get_atlassian_account_id(self, email: str) -> str | None:
        cursor = self.conn.execute(
            "SELECT atlassian_account_id FROM user_references WHERE email = ?",
            (email.lower(),),
        )
        row = cursor.fetchone()
        return row[0] if row else None


def _build_store() -> SQLiteConversationStore:
    settings = get_settings()
    return SQLiteConversationStore(
        db_path=settings.sqlite_db_path,
        in_memory=settings.use_in_memory_conversations,
    )


conversation_store = _build_store()


def get_conversation_store() -> SQLiteConversationStore:
    return conversation_store
