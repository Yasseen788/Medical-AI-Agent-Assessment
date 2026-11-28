import os
import hashlib
import time
from datetime import datetime
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo('America/Toronto')
from database import get_connection

USER_DAILY_LIMIT = 10
GLOBAL_DAILY_LIMIT = 50
GLOBAL_MONTHLY_LIMIT = 300
MAX_INPUT_CHARS = 2000
COOLDOWN_SECONDS = 15
DUPLICATE_SECONDS = 120

def initialize_usage():
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS api_requests (
            id INTEGER PRIMARY KEY, owner_email TEXT NOT NULL,
            day TEXT NOT NULL, requested_at REAL NOT NULL,
            fingerprint TEXT NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_api_day ON api_requests(day, owner_email)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_api_owner ON api_requests(owner_email, requested_at)")

def counts(conn, owner, day):
    return (conn.execute("SELECT COUNT(*) FROM api_requests WHERE day=? AND owner_email=?", (day, owner)).fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM api_requests WHERE day=?", (day,)).fetchone()[0])

def usage_today(owner):
    with get_connection() as conn:
        return counts(conn, owner, datetime.now(EASTERN).date().isoformat())

def reserve_request(owner, kind, payload):
    if os.getenv('MEDICAI_DISABLE_AI', '').lower() in ('1', 'true', 'yes'):
        return 'AI requests are temporarily disabled.'
    if not owner or not isinstance(payload, str) or len(payload) > 12000:
        return 'Invalid request.'
    fingerprint = hashlib.sha256((kind + ":" + " ".join(payload.casefold().split())).encode()).hexdigest()
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = time.time()
        day = datetime.fromtimestamp(now, EASTERN).date().isoformat()
        personal, total = counts(conn, owner, day)
        monthly = conn.execute('SELECT COUNT(*) FROM api_requests WHERE day LIKE ?', (day[:7] + "-%",)).fetchone()[0]
        if monthly >= GLOBAL_MONTHLY_LIMIT:
            return 'Monthly application request limit reached.'
        if personal >= USER_DAILY_LIMIT or total >= GLOBAL_DAILY_LIMIT:
            return "Daily request limit reached. Resets at midnight Eastern Time."
        if conn.execute("SELECT 1 FROM api_requests WHERE owner_email=? AND fingerprint=? AND requested_at>? LIMIT 1", (owner, fingerprint, now-DUPLICATE_SECONDS)).fetchone():
            return "Duplicate request blocked for two minutes."
        last = conn.execute("SELECT MAX(requested_at) FROM api_requests WHERE owner_email=?", (owner,)).fetchone()[0]
        if last is not None and now-last < COOLDOWN_SECONDS:
            return "Please wait 15 seconds between requests."
        conn.execute("INSERT INTO api_requests(owner_email, day, requested_at, fingerprint) VALUES (?, ?, ?, ?)", (owner, day, now, fingerprint))
    return None
