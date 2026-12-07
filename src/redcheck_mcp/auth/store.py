"""What has to survive a restart: registered OAuth clients, and which client each issued token belongs to.

SQLite from the standard library, one short connection per operation: the volume is a handful of rows and the
server runs as one process. Tokens are kept as SHA-256 hashes only.
"""

from __future__ import annotations

import hashlib
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from mcp.shared.auth import OAuthClientInformationFull

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    client_id TEXT PRIMARY KEY,
    info TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS issued_tokens (
    token_hash TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
"""


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthStore:
    def __init__(self, data_dir: str | Path):
        directory = Path(data_dir)
        directory.mkdir(parents=True, exist_ok=True)
        self._path = directory / "oauth.sqlite3"
        with closing(self._connect()) as db, db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path)

    def save_client(self, client: OAuthClientInformationFull) -> None:
        with closing(self._connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO clients (client_id, info, created_at) VALUES (?, ?, ?)",
                       (client.client_id, client.model_dump_json(), int(time.time())))

    def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT info FROM clients WHERE client_id = ?", (client_id,)).fetchone()
        return OAuthClientInformationFull.model_validate_json(row[0]) if row else None

    def save_issued_token(self, token: str, client_id: str, expires_at: int) -> None:
        now = int(time.time())
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM issued_tokens WHERE expires_at < ?", (now,))
            db.execute("INSERT OR REPLACE INTO issued_tokens (token_hash, client_id, expires_at) VALUES (?, ?, ?)",
                       (token_hash(token), client_id, expires_at))

    def client_of_token(self, token: str) -> str | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT client_id FROM issued_tokens WHERE token_hash = ?",
                             (token_hash(token),)).fetchone()
        return row[0] if row else None
