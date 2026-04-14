from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import Any

from .models import StoredMessage, utc_now


class EventStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def initialize(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL;")
            connection.execute("PRAGMA synchronous=NORMAL;")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_key TEXT UNIQUE,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.commit()

    def insert_message(self, payload: Any, event_key: str | None = None) -> tuple[StoredMessage, bool]:
        payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        created_at = utc_now()

        with self._connect() as connection:
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO messages (event_key, payload_json, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (event_key, payload_json, created_at),
                )
                connection.commit()
                message = StoredMessage(
                    id=int(cursor.lastrowid),
                    event_key=event_key,
                    payload=payload,
                    created_at=created_at,
                )
                return message, False
            except sqlite3.IntegrityError:
                if not event_key:
                    raise
                message = self.get_by_event_key(event_key, connection)
                if message is None:
                    raise
                return message, True

    def get_by_event_key(
        self,
        event_key: str,
        connection: sqlite3.Connection | None = None,
    ) -> StoredMessage | None:
        owns_connection = connection is None
        connection = connection or self._connect()
        try:
            row = connection.execute(
                """
                SELECT id, event_key, payload_json, created_at
                FROM messages
                WHERE event_key = ?
                """,
                (event_key,),
            ).fetchone()
            return self._row_to_message(row) if row else None
        finally:
            if owns_connection:
                connection.close()

    def fetch_since(self, since_id: int = 0, until_id: int | None = None) -> list[StoredMessage]:
        query = """
            SELECT id, event_key, payload_json, created_at
            FROM messages
            WHERE id > ?
        """
        params: list[Any] = [since_id]
        if until_id is not None:
            query += " AND id <= ?"
            params.append(until_id)
        query += " ORDER BY id ASC"

        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._row_to_message(row) for row in rows]

    def latest_id(self) -> int:
        with self._connect() as connection:
            row = connection.execute("SELECT COALESCE(MAX(id), 0) FROM messages").fetchone()
        return int(row[0])

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=30.0)
        connection.row_factory = sqlite3.Row
        return connection

    def _row_to_message(self, row: sqlite3.Row) -> StoredMessage:
        return StoredMessage(
            id=int(row["id"]),
            event_key=row["event_key"],
            payload=json.loads(row["payload_json"]),
            created_at=row["created_at"],
        )
