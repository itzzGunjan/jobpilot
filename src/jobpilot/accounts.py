"""People who use the web app, and where each person's files live.

Every account has its own workspace folder: profile.yaml, resume, jobs database,
application history and browser login. Nothing is shared between accounts."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    picture TEXT,
    google_sub TEXT UNIQUE,
    password_hash TEXT,           -- NULL for Google-only accounts
    home TEXT NOT NULL,           -- this person's workspace folder
    created_at TEXT NOT NULL,
    last_login TEXT
);
"""

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AccountError(ValueError):
    """A problem to show the person (bad password, email taken, ...)."""


@dataclass
class User:
    id: str
    email: str
    name: str
    picture: str | None
    home: Path

    @property
    def profile_path(self) -> Path:
        return self.home / "profile.yaml"

    @property
    def db_path(self) -> Path:
        return self.home / "data" / "jobpilot.db"

    @property
    def onboarded(self) -> bool:
        return self.profile_path.exists()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt, digest = stored.split("$")
    test = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(test.hex(), digest)


class Accounts:
    def __init__(self, path: Path, users_root: Path, owner: tuple[str, Path] | None = None):
        """owner: (email, folder). Whoever signs up with that email gets that existing
        folder as their workspace, so the person who already uses jobpilot from the
        command line sees their own jobs and history in the web app."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.users_root = users_root
        self.owner = owner

    # -- lookups -----------------------------------------------------------------

    def _user(self, row) -> User | None:
        if not row:
            return None
        return User(row["id"], row["email"], row["name"], row["picture"], Path(row["home"]))

    def get(self, user_id: str | None) -> User | None:
        if not user_id:
            return None
        return self._user(self.conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())

    def by_email(self, email: str) -> User | None:
        return self._user(self.conn.execute(
            "SELECT * FROM users WHERE email=?", (email.strip(),)).fetchone())

    def by_google(self, sub: str) -> User | None:
        return self._user(self.conn.execute(
            "SELECT * FROM users WHERE google_sub=?", (sub,)).fetchone())

    # -- sign up / sign in -------------------------------------------------------

    def _create(self, email: str, name: str, *, password: str | None = None,
                google_sub: str | None = None, picture: str | None = None) -> User:
        email = email.strip()
        if not EMAIL.match(email):
            raise AccountError("Please enter a valid email address.")
        if self.by_email(email):
            raise AccountError("An account with this email already exists. Sign in instead.")
        user_id = secrets.token_hex(8)
        if self.owner and email.lower() == self.owner[0].lower():
            home = self.owner[1]
        else:
            home = self.users_root / user_id
        (home / "data").mkdir(parents=True, exist_ok=True)
        self.conn.execute(
            "INSERT INTO users (id, email, name, picture, google_sub, password_hash, home, created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (user_id, email, name.strip() or email.split("@")[0], picture, google_sub,
             hash_password(password) if password else None, str(home),
             datetime.now().isoformat(timespec="seconds")),
        )
        self.conn.commit()
        return self.get(user_id)

    def sign_up(self, email: str, name: str, password: str) -> User:
        if len(password) < 8:
            raise AccountError("Use a password of at least 8 characters.")
        return self._create(email, name, password=password)

    def sign_in(self, email: str, password: str) -> User:
        row = self.conn.execute("SELECT * FROM users WHERE email=?", (email.strip(),)).fetchone()
        if not row or not check_password(password, row["password_hash"]):
            if row and not row["password_hash"]:
                raise AccountError("This account uses Google. Continue with Google instead.")
            raise AccountError("Email or password is incorrect.")
        self._touch(row["id"])
        return self._user(row)

    def google(self, sub: str, email: str, name: str, picture: str | None) -> User:
        """Sign in with a verified Google identity, creating or linking the account."""
        user = self.by_google(sub)
        if not user:
            existing = self.by_email(email)
            if existing:  # same email signed up with a password before: link Google to it
                self.conn.execute("UPDATE users SET google_sub=? WHERE id=?", (sub, existing.id))
                self.conn.commit()
                user = existing
            else:
                user = self._create(email, name, google_sub=sub, picture=picture)
        if picture:
            self.conn.execute("UPDATE users SET picture=? WHERE id=?", (picture, user.id))
        self._touch(user.id)
        return self.get(user.id)

    def _touch(self, user_id: str) -> None:
        self.conn.execute("UPDATE users SET last_login=? WHERE id=?",
                          (datetime.now().isoformat(timespec="seconds"), user_id))
        self.conn.commit()
