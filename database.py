"""EcoTrack SQLite persistence layer: users, sessions, monthly snapshots, goals."""

import hashlib
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ecotrack.db")
# Railway mounts persistent storage at /data. Local Windows/Linux runs keep the
# original project-local database unless ECOTRACK_DB_PATH is explicitly set.
DB_PATH = os.environ.get("ECOTRACK_DB_PATH") or DEFAULT_DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    created_at TEXT NOT NULL,
    region TEXT NOT NULL,
    inputs_json TEXT NOT NULL,
    total REAL NOT NULL,
    breakdown_json TEXT NOT NULL,
    UNIQUE(user_id, month)
);

CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    gtype TEXT NOT NULL CHECK (gtype IN ('total', 'reduction')),
    target REAL NOT NULL,
    deadline TEXT,
    created_at TEXT NOT NULL
);
"""


def connect():
    # Create the directory for mounted volumes as well as the default project
    # directory. This keeps first startup working on a fresh Railway volume.
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    # A single shared database can receive writes from several FastAPI worker
    # threads. WAL permits concurrent readers; busy_timeout lets the writer
    # wait briefly instead of failing immediately with "database is locked".
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def init_db():
    with connect() as conn:
        # WAL is persistent for file-backed databases and is especially useful
        # for the shared leaderboard and multi-user snapshot writes.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------- users

def create_user(username, display_name, password):
    salt, digest = hash_password(password)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO users (username, display_name, password_hash, salt, created_at) VALUES (?,?,?,?,?)",
            (username, display_name, digest, salt, now_iso()),
        )
        return cur.lastrowid


def get_user_by_username(username):
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    return dict(row) if row else None


def get_user_by_id(user_id):
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000).hex()
    return salt, digest


def verify_password(password, salt, expected_digest):
    _, digest = hash_password(password, salt)
    return secrets.compare_digest(digest, expected_digest)


# ---------------------------------------------------------------- sessions

def create_session(user_id):
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
            (token, user_id, now_iso(), expires),
        )
    return token


def get_user_by_session(token):
    if not token:
        return None
    with connect() as conn:
        row = conn.execute(
            """SELECT u.* FROM sessions s
               JOIN users u ON u.id = s.user_id
               WHERE s.token = ? AND s.expires_at > ?""",
            (token, now_iso()),
        ).fetchone()
    return dict(row) if row else None


def delete_session(token):
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


# ---------------------------------------------------------------- snapshots

def upsert_snapshot(user_id, month, region, inputs_json, total, breakdown_json):
    with connect() as conn:
        conn.execute(
            """INSERT INTO snapshots (user_id, month, created_at, region, inputs_json, total, breakdown_json)
               VALUES (?,?,?,?,?,?,?)
               ON CONFLICT(user_id, month) DO UPDATE SET
                 region = excluded.region,
                 inputs_json = excluded.inputs_json,
                 total = excluded.total,
                 breakdown_json = excluded.breakdown_json,
                 created_at = excluded.created_at""",
            (user_id, month, now_iso(), region, inputs_json, total, breakdown_json),
        )


def get_snapshots(user_id):
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM snapshots WHERE user_id = ? ORDER BY month ASC", (user_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_latest_snapshot(user_id):
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM snapshots WHERE user_id = ? ORDER BY month DESC LIMIT 1", (user_id,)
        ).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------- goals

def insert_goal(user_id, gtype, target, deadline=None):
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO goals (user_id, gtype, target, deadline, created_at) VALUES (?,?,?,?,?)",
            (user_id, gtype, target, deadline, now_iso()),
        )
        return cur.lastrowid


def get_goals(user_id):
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM goals WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
        ).fetchall()
    return [dict(r) for r in rows]


def delete_goal(user_id, goal_id):
    with connect() as conn:
        cur = conn.execute("DELETE FROM goals WHERE id = ? AND user_id = ?", (goal_id, user_id))
        return cur.rowcount > 0


# ---------------------------------------------------------------- leaderboard

def leaderboard_rows():
    """Per-user summary for everyone who has logged at least one footprint."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT u.id AS user_id, u.username, u.display_name, COUNT(s.id) AS months,
                      (SELECT s2.total FROM snapshots s2 WHERE s2.user_id = u.id
                         ORDER BY s2.month ASC LIMIT 1) AS base_total,
                      (SELECT s3.total FROM snapshots s3 WHERE s3.user_id = u.id
                         ORDER BY s3.month DESC LIMIT 1) AS current_total
               FROM users u
               JOIN snapshots s ON s.user_id = u.id
               GROUP BY u.id"""
        ).fetchall()
    return [dict(r) for r in rows]
