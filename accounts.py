"""Local accounts and browser sessions for Campus Learning AI."""

import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from threading import BoundedSemaphore

SESSION_SECONDS = 7 * 24 * 60 * 60
COOKIE_NAME = "campus_session"
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
HASH_SLOTS = BoundedSemaphore(2)


class AccountError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def password_hash(password, salt):
    with HASH_SLOTS:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**16, r=8, p=1, maxmem=96 * 1024**2, dklen=32)


def token_hash(token):
    return hashlib.sha256(token.encode()).digest()


class Accounts:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash BLOB PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    expires_at INTEGER NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    def authenticate(self, email, password, register=False, previous_token=""):
        email = email.strip().casefold()
        if len(email) > 254 or not EMAIL.fullmatch(email) or not password or len(password) > 128:
            raise AccountError("details" if register else "credentials")

        if register:
            if len(password) < 12:
                raise AccountError("password")
            salt = secrets.token_bytes(16)
            digest = password_hash(password, salt)
        else:
            with self.connect() as db:
                user = db.execute("SELECT id, salt, password_hash FROM users WHERE email = ?", (email,)).fetchone()
            salt, digest = user[1:] if user else (bytes(16), bytes(32))
            if not hmac.compare_digest(digest, password_hash(password, salt)) or not user:
                raise AccountError("credentials")
            user_id = user[0]

        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with self.connect() as db:
            if register:
                cursor = db.execute(
                    "INSERT INTO users (email, salt, password_hash) VALUES (?, ?, ?) ON CONFLICT(email) DO NOTHING",
                    (email, salt, digest),
                )
                if cursor.rowcount == 0:
                    raise AccountError("exists")
                user_id = cursor.lastrowid
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            if TOKEN.fullmatch(previous_token):
                db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(previous_token),))
            db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_hash(token), user_id, now + SESSION_SECONDS))
        return token

    def current_email(self, token):
        if not TOKEN.fullmatch(token):
            return None
        with self.connect() as db:
            row = db.execute("""
                SELECT users.email FROM sessions JOIN users ON sessions.user_id = users.id
                WHERE token_hash = ? AND expires_at > ?
            """, (token_hash(token), int(time.time()))).fetchone()
        return row[0] if row else None

    def sign_out(self, token):
        if TOKEN.fullmatch(token):
            with self.connect() as db:
                db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
