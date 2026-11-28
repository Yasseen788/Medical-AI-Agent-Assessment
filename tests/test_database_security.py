import tempfile
from cryptography.fernet import Fernet
import unittest
from pathlib import Path
from unittest.mock import patch
import database
import usage_limits

class DatabaseSecurityTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict('os.environ', {'MEDICAI_DATA_KEY': Fernet.generate_key().decode('ascii')})
        env.start()
        self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.patcher = patch.object(database, "DB_PATH", Path(self.temp.name) / "test.db")
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        database.initialize_database()
        usage_limits.initialize_usage()

    def test_account_isolation(self):
        chat = database.create_chat("a@example.test")
        self.assertIsNone(database.get_chat(chat, "b@example.test"))
        self.assertFalse(database.delete_chat(chat, "b@example.test"))
        with self.assertRaises(ValueError):
            database.add_message(chat, "b@example.test", "user", "test")

    def test_cascade_delete(self):
        chat = database.create_chat("a@example.test")
        database.add_message(chat, "a@example.test", "user", "test")
        self.assertTrue(database.delete_chat(chat, "a@example.test"))
        with database.get_connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)

    def test_quota(self):
        with patch.object(usage_limits, "USER_DAILY_LIMIT", 1), patch.dict("os.environ", {"MEDICAI_DISABLE_AI": "false"}):
            self.assertIsNone(usage_limits.reserve_request("a@example.test", "chat", "first"))
            self.assertIsNotNone(usage_limits.reserve_request("a@example.test", "chat", "second"))

    def test_expiry(self):
        chat = database.create_chat("a@example.test")
        with database.get_connection() as conn:
            conn.execute("UPDATE chats SET updated_at=? WHERE id=?", ("2000-01-01T00:00:00+00:00", chat))
        database.purge_expired_chats()
        self.assertIsNone(database.get_chat(chat, "a@example.test"))
