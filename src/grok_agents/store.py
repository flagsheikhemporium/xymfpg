# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""State: sqlite through the stdlib, no ORM.

Two tables. `leads` is what the scout found, `messages` is the ledger. Every
read that reconstructs a thread goes back through Thread, so the address check
runs on the way out of storage as well as on the way in.

Both tables carry a `team` column. A solo desk writes "" and never notices; a
league run writes one team per row, and `team=` on every read is what keeps four
competing desks from reading each other's work. See teams.py.

Thread safety: a league runs its teams concurrently, so every statement goes
through one lock and the connection is opened with check_same_thread=False.
sqlite is fine with that; two threads writing the same row is what it is not
fine with, and teams by construction never touch the same row.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from .models import Lead, Message, Stage
from .thread import Thread

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    lead_id       TEXT PRIMARY KEY,
    address       TEXT NOT NULL,
    symbol        TEXT NOT NULL DEFAULT '',
    source        TEXT NOT NULL,
    discovered_at REAL NOT NULL,
    metrics       TEXT NOT NULL DEFAULT '{}',
    team          TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS messages (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id TEXT NOT NULL,
    stage   TEXT NOT NULL,
    address TEXT NOT NULL,
    role    TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    ts      REAL NOT NULL,
    team    TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_messages_lead ON messages (lead_id);
CREATE INDEX IF NOT EXISTS idx_messages_ts ON messages (ts);
CREATE INDEX IF NOT EXISTS idx_messages_team ON messages (team);
CREATE INDEX IF NOT EXISTS idx_leads_team ON leads (team);
"""


class Store:
    """A sqlite-backed ledger. Use as a context manager or call close()."""

    def __init__(self, path: str | Path = "desk.db") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def _migrate(self) -> None:
        """Add the team column to a database written before teams existed."""
        for table in ("leads", "messages"):
            columns = {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")}
            if "team" not in columns:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN team TEXT NOT NULL DEFAULT ''")

    def _query(self, sql: str, args: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, tuple(args)).fetchall()

    def _write(self, sql: str, args: Sequence[Any] = ()) -> None:
        with self.lock:
            self.conn.execute(sql, tuple(args))
            self.conn.commit()

    # -- writes ---------------------------------------------------------

    def save_lead(self, lead: Lead) -> None:
        self._write(
            "INSERT OR REPLACE INTO leads "
            "(lead_id, address, symbol, source, discovered_at, metrics, team) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                lead.lead_id,
                lead.address,
                lead.symbol,
                lead.source,
                lead.discovered_at,
                json.dumps(lead.metrics, default=str),
                lead.team,
            ),
        )

    def append_message(self, message: Message) -> Message:
        """Append to the ledger, re-running the thread checks first."""
        with self.lock:
            existing = self.load_messages(message.lead_id)
            if existing:
                Thread.from_messages([*existing, message])
            self._write(
                "INSERT INTO messages (lead_id, stage, address, role, payload, ts, team) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    message.lead_id,
                    message.stage.value,
                    message.address,
                    message.role,
                    json.dumps(message.payload, default=str),
                    message.ts,
                    message.team,
                ),
            )
        return message

    # -- reads ----------------------------------------------------------

    def load_lead(self, lead_id: str) -> Lead | None:
        rows = self._query("SELECT * FROM leads WHERE lead_id = ?", (lead_id,))
        return _row_to_lead(rows[0]) if rows else None

    def iter_leads(self, since: float | None = None, team: str | None = None) -> Iterator[Lead]:
        sql = "SELECT * FROM leads"
        clauses: list[str] = []
        args: list[Any] = []
        if since is not None:
            clauses.append("discovered_at >= ?")
            args.append(since)
        if team is not None:
            clauses.append("team = ?")
            args.append(team)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY discovered_at ASC"
        yield from (_row_to_lead(row) for row in self._query(sql, args))

    def teams(self) -> list[str]:
        """Every team that has written to this ledger, "" included if a solo desk did."""
        return [row["team"] for row in self._query("SELECT DISTINCT team FROM leads ORDER BY team")]

    def load_messages(
        self,
        lead_id: str | None = None,
        since: float | None = None,
        team: str | None = None,
    ) -> list[Message]:
        """The ledger, filtered. `team=` is how a team is kept blind to the others."""
        sql = "SELECT * FROM messages"
        clauses: list[str] = []
        args: list[Any] = []
        if lead_id is not None:
            clauses.append("lead_id = ?")
            args.append(lead_id)
        if since is not None:
            clauses.append("ts >= ?")
            args.append(since)
        if team is not None:
            clauses.append("team = ?")
            args.append(team)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY ts ASC, id ASC"
        return [_row_to_message(row) for row in self._query(sql, args)]

    def load_thread(self, lead_id: str) -> Thread:
        """Rebuild one thread. Raises if storage holds an inconsistent ledger."""
        messages = self.load_messages(lead_id)
        if not messages:
            raise KeyError(f"no messages stored for lead {lead_id!r}")
        return Thread.from_messages(messages)


def _row_to_lead(row: sqlite3.Row) -> Lead:
    return Lead(
        lead_id=row["lead_id"],
        address=row["address"],
        symbol=row["symbol"],
        source=row["source"],
        discovered_at=row["discovered_at"],
        metrics=json.loads(row["metrics"]),
        team=row["team"],
    )


def _row_to_message(row: sqlite3.Row) -> Message:
    return Message(
        lead_id=row["lead_id"],
        stage=Stage(row["stage"]),
        address=row["address"],
        role=row["role"],
        payload=json.loads(row["payload"]),
        ts=row["ts"],
        team=row["team"],
    )
