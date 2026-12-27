"""
Local database: command history and saved snippets.

SQLite in WAL mode, so the terminal and the web app can use it at the same time. Listing
pages by id, which stays fast however long the history gets.
"""

from __future__ import annotations

import logging
import re
import shlex
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from omnishell.redact import clip, redact

logger = logging.getLogger(__name__)

MAX_OUTPUT = 5000

# Each entry upgrades the database by one version. Append only; never edit.
# Version 1 creates the table v3 used, so existing history carries over.
MIGRATIONS = (
    """
    CREATE TABLE IF NOT EXISTS history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT NOT NULL,
        query TEXT NOT NULL,
        command TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'unknown',
        output TEXT DEFAULT '',
        mode TEXT DEFAULT 'pro',
        provider TEXT DEFAULT 'groq'
    );
    """,
    """
    ALTER TABLE history ADD COLUMN exit_code INTEGER;
    ALTER TABLE history ADD COLUMN duration_ms INTEGER;
    ALTER TABLE history ADD COLUMN cwd TEXT DEFAULT '';
    CREATE INDEX history_status ON history (status, id);
    CREATE TABLE snippets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        command TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        uses INTEGER NOT NULL DEFAULT 0
    );
    """,
)

HISTORY_COLUMNS = (
    "id", "timestamp", "query", "command", "status", "mode", "provider", "exit_code", "duration_ms", "cwd",
)  # fmt: skip


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        with self._connect() as db:
            if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                try:
                    db.execute("PRAGMA journal_mode = WAL")
                except sqlite3.OperationalError:
                    pass  # another process is switching it at this moment
            if db.execute("PRAGMA user_version").fetchone()[0] < len(MIGRATIONS):
                self._migrate(db)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:  # commit, or roll back on error
                yield db
        finally:
            db.close()

    @staticmethod
    def _migrate(db: sqlite3.Connection) -> None:
        db.execute("BEGIN IMMEDIATE")  # two processes may start at once
        version = db.execute("PRAGMA user_version").fetchone()[0]
        for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
            for statement in filter(str.strip, script.split(";")):
                db.execute(statement)
            db.execute(f"PRAGMA user_version = {number}")

    # -- history -----------------------------------------------------------------

    def add_history(
        self, query: str, command: str, status: str, *, output: str = "", mode: str = "", provider: str = "",
        exit_code: int | None = None, duration_ms: int | None = None, cwd: str = "",
    ) -> int:  # fmt: skip
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO history (timestamp, query, command, status, output, mode, provider,"
                " exit_code, duration_ms, cwd) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    datetime.now().isoformat(timespec="seconds"), redact(query), redact(command), status,
                    clip(redact(output), MAX_OUTPUT), mode, provider, exit_code, duration_ms, cwd,
                ),
            )  # fmt: skip
            return int(cursor.lastrowid or 0)

    def history(
        self, *, search: str = "", status: str = "", before: int | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Newest first. Pass the last id you have as ``before`` to get the next page."""
        where, values = ["1"], []
        if search:
            pattern = "%" + re.sub(r"([\\%_])", r"\\\1", search) + "%"
            where.append("(query LIKE ? ESCAPE '\\' OR command LIKE ? ESCAPE '\\')")
            values += [pattern, pattern]
        if status:
            where.append("status = ?")
            values.append(status)
        if before is not None:
            where.append("id < ?")
            values.append(before)
        with self._connect() as db:
            rows = db.execute(
                f"SELECT {', '.join(HISTORY_COLUMNS)} FROM history WHERE {' AND '.join(where)}"
                " ORDER BY id DESC LIMIT ?",
                (*values, max(1, min(limit, 500))),
            )
            return [dict(row) for row in rows]

    def history_entry(self, entry_id: int) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM history WHERE id = ?", (entry_id,)).fetchone()
            return dict(row) if row else None

    def delete_history(self, entry_id: int | None = None) -> int:
        """Delete one entry, or all of them."""
        with self._connect() as db:
            if entry_id is None:
                return db.execute("DELETE FROM history").rowcount
            return db.execute("DELETE FROM history WHERE id = ?", (entry_id,)).rowcount

    def stats(self) -> dict[str, Any]:
        with self._connect() as db:
            counts = dict(db.execute("SELECT status, COUNT(*) FROM history GROUP BY status").fetchall())
        success, failed = counts.get("success", 0), counts.get("failed", 0)
        finished = success + failed
        return {
            "total": sum(counts.values()),
            "success": success,
            "failed": failed,
            "success_rate": round(100 * success / finished, 1) if finished else None,
        }

    # -- snippets ----------------------------------------------------------------

    def snippets(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM snippets ORDER BY uses DESC, name")
            return [_with_fields(row) for row in rows]

    def snippet(self, name: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM snippets WHERE name = ?", (name,)).fetchone()
            return _with_fields(row) if row else None

    def save_snippet(self, name: str, command: str, description: str = "") -> dict[str, Any]:
        """Create the snippet, or replace the one with that name."""
        name, command = name.strip(), command.strip()
        if not re.fullmatch(r"[\w][\w.-]{0,63}", name):
            raise ValueError("Use letters, numbers, dots, dashes and underscores for the name.")
        if not command:
            raise ValueError("The command is empty.")
        with self._connect() as db:
            db.execute(
                "INSERT INTO snippets (name, command, description) VALUES (?, ?, ?)"
                " ON CONFLICT (name) DO UPDATE SET command = excluded.command,"
                " description = excluded.description",
                (name, command, description.strip()),
            )
        saved = self.snippet(name)
        assert saved is not None
        return saved

    def delete_snippet(self, name: str) -> bool:
        with self._connect() as db:
            return db.execute("DELETE FROM snippets WHERE name = ?", (name,)).rowcount > 0

    def count_snippet_use(self, name: str) -> None:
        with self._connect() as db:
            db.execute("UPDATE snippets SET uses = uses + 1 WHERE name = ?", (name,))


# --------------------------------------------------------------------------------------
# Snippet placeholders: {{name}} or {{name=default}}
# --------------------------------------------------------------------------------------

_PLACEHOLDER = re.compile(r"\{\{\s*([\w-]+)\s*(?:=([^{}]*))?\}\}")


def snippet_fields(command: str) -> list[dict[str, str | None]]:
    fields: dict[str, str | None] = {}
    for match in _PLACEHOLDER.finditer(command):
        name, default = match.groups()
        if fields.get(name) is None:
            fields[name] = default
    return [{"name": name, "default": default} for name, default in fields.items()]


def _with_fields(row: sqlite3.Row) -> dict[str, Any]:
    return {**dict(row), "fields": snippet_fields(row["command"])}


def fill_snippet(command: str, values: dict[str, str], family: str) -> str:
    """Insert values, quoted for the shell so they are always data and never code."""
    defaults = {f["name"]: f["default"] for f in snippet_fields(command)}
    missing = [n for n, d in defaults.items() if d is None and not values.get(str(n))]
    if missing:
        raise ValueError(f"Missing: {', '.join(map(str, missing))}")

    def insert(match: re.Match[str]) -> str:
        name = match.group(1)
        value = values.get(name) or defaults[name] or ""
        return _quote(value, _open_quote(command[: match.start()], family), family)

    return _PLACEHOLDER.sub(insert, command)


def _open_quote(text: str, family: str) -> str:
    """The quote character still open at the end of ``text``, if any."""
    escape = "`" if family == "powershell" else "\\"
    quote, i = "", 0
    while i < len(text):
        ch = text[i]
        if ch == escape and quote != "'":
            i += 1
        elif quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        i += 1
    return quote


def _quote(value: str, inside: str, family: str) -> str:
    powershell = family == "powershell"
    if inside == '"':
        return (
            re.sub('([`"$\u201c\u201d\u201e])', r"`\1", value) if powershell else re.sub(r'([\\`"$])', r"\\\1", value)
        )
    if inside == "'":
        # PowerShell also treats typographic quotes as quotes.
        return re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", value) if powershell else value.replace("'", "'\\''")
    if re.fullmatch(r"[\w./:@%+=\\-]+" if powershell else r"[\w./:@%+=-]+", value, re.ASCII):
        return value
    if powershell:
        return "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", value) + "'"
    return shlex.quote(value)
