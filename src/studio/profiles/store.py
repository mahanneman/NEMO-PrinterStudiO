"""SQLite persistence: profiles and app settings, with schema versioning."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from ..errors import ProfileError
from .model import PrinterProfile

SCHEMA_VERSION = 1
_MIGRATIONS = {
    1: """
    CREATE TABLE printer_profiles (
        name TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT (datetime('now')));
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
}


class Database:
    def __init__(self, path: str | Path = ":memory:"):
        self.conn = sqlite3.connect(str(path))
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    def _migrate(self) -> None:
        ver = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if ver > SCHEMA_VERSION:
            raise ProfileError(f"database schema {ver} is newer than this application ({SCHEMA_VERSION})")
        for v in range(ver + 1, SCHEMA_VERSION + 1):
            with self.conn:
                self.conn.executescript(_MIGRATIONS[v])
                self.conn.execute(f"PRAGMA user_version={v}")

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self.conn:
            yield self.conn

    def close(self) -> None:
        self.conn.close()


class ProfileStore:
    """The only reader/writer of printer profiles."""

    def __init__(self, db: Database):
        self.db = db

    def save(self, profile: PrinterProfile) -> None:
        profile.validate()
        with self.db.tx() as c:
            c.execute("INSERT INTO printer_profiles(name,data) VALUES(?,?) "
                      "ON CONFLICT(name) DO UPDATE SET data=excluded.data, updated_at=datetime('now')",
                      (profile.name, profile.to_json()))

    def load(self, name: str) -> PrinterProfile:
        row = self.db.conn.execute("SELECT data FROM printer_profiles WHERE name=?", (name,)).fetchone()
        if row is None:
            raise ProfileError(f"no such profile: {name}")
        return PrinterProfile.from_json(row[0])

    def names(self) -> list[str]:
        return [r[0] for r in self.db.conn.execute("SELECT name FROM printer_profiles ORDER BY name")]

    def delete(self, name: str) -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM printer_profiles WHERE name=?", (name,))


class SettingsStore:
    def __init__(self, db: Database):
        self.db = db

    def get(self, key: str, default: Optional[str] = None) -> Optional[str]:
        row = self.db.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set(self, key: str, value: str) -> None:
        with self.db.tx() as c:
            c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (key, value))
