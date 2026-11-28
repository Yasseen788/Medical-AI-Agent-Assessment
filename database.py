import sqlite3
import os
from cryptography.fernet import Fernet
from dotenv import load_dotenv

load_dotenv()

def _cipher():
    key = os.getenv('MEDICAI_DATA_KEY')
    if not key:
        raise RuntimeError('Missing database encryption configuration')
    return Fernet(key.encode('ascii'))

def _encrypt(value):
    return 'enc:v1:' + _cipher().encrypt(value.encode('utf-8')).decode('ascii')

def _decrypt(value):
    if not value.startswith('enc:v1:'):
        raise RuntimeError('Unencrypted legacy data requires migration')
    return _cipher().decrypt(value[7:].encode('ascii')).decode('utf-8')

from pathlib import Path
from datetime import datetime, timezone, timedelta

DB_PATH = Path(__file__).parent / "database" / "chats.db"


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA secure_delete = ON")
    DB_PATH.chmod(0o600)
    return connection


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def initialize_database():
    _cipher()
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_email TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT 'New assessment',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                owner_email TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                message_type TEXT NOT NULL DEFAULT 'text',
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(chat_id) REFERENCES chats(id) ON DELETE CASCADE
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_chats_owner ON chats(owner_email)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id)"
        )


def migrate_legacy_content():
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for table, field in (("chats", "title"), ("messages", "content")):
            for row in conn.execute(f"SELECT id, {field} FROM {table}").fetchall():
                value = row[field]
                if not value.startswith("enc:v1:"):
                    conn.execute(f"UPDATE {table} SET {field}=? WHERE id=?", (_encrypt(value), row["id"]))
                else:
                    _decrypt(value)


def purge_expired_chats():
    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    with get_connection() as conn:
        conn.execute("DELETE FROM chats WHERE updated_at < ?", (cutoff,))


def create_chat(owner_email, title="New assessment"):
    timestamp = now_utc()
    with get_connection() as conn:
        cursor = conn.execute(
            """INSERT INTO chats (owner_email, title, created_at, updated_at)
               VALUES (?, ?, ?, ?)""",
            (owner_email, _encrypt(title), timestamp, timestamp),
        )
        return cursor.lastrowid


def list_chats(owner_email):
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT id, title, created_at, updated_at FROM chats
               WHERE owner_email = ? ORDER BY updated_at DESC""",
            (owner_email,),
        ).fetchall()
        return [dict(row, title=_decrypt(row["title"])) for row in rows]


def get_chat(chat_id, owner_email):
    with get_connection() as conn:
        chat = conn.execute(
            """SELECT id, owner_email, title, created_at, updated_at FROM chats
               WHERE id = ? AND owner_email = ?""",
            (chat_id, owner_email),
        ).fetchone()
        if chat is None:
            return None

        messages = conn.execute(
            """SELECT id, role, message_type, content, created_at FROM messages
               WHERE chat_id = ? AND owner_email = ? ORDER BY id ASC""",
            (chat_id, owner_email),
        ).fetchall()

        result = dict(chat, title=_decrypt(chat["title"]))
        result["messages"] = [dict(row, content=_decrypt(row["content"])) for row in messages]
        return result


def add_message(chat_id, owner_email, role, content, message_type="text"):
    timestamp = now_utc()
    with get_connection() as conn:
        owned_chat = conn.execute(
            "SELECT id FROM chats WHERE id = ? AND owner_email = ?",
            (chat_id, owner_email),
        ).fetchone()
        if owned_chat is None:
            raise ValueError("Conversation not found for this account.")

        conn.execute(
            """INSERT INTO messages
               (chat_id, owner_email, role, message_type, content, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (chat_id, owner_email, role, message_type, _encrypt(content), timestamp),
        )
        conn.execute(
            "UPDATE chats SET updated_at = ? WHERE id = ? AND owner_email = ?",
            (timestamp, chat_id, owner_email),
        )


def update_chat_title(chat_id, owner_email, title):
    with get_connection() as conn:
        conn.execute(
            """UPDATE chats SET title = ?, updated_at = ?
               WHERE id = ? AND owner_email = ?""",
            (_encrypt(title), now_utc(), chat_id, owner_email),
        )


def delete_chat(chat_id, owner_email):
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM chats WHERE id = ? AND owner_email = ?", (chat_id, owner_email))
        return cursor.rowcount == 1
