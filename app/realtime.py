from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
import uuid

from fastapi import WebSocket

from .models import StoredMessage


@dataclass(slots=True)
class LiveConnection:
    connection_id: str
    client_id: str
    websocket: WebSocket
    min_live_id: int
    queue: asyncio.Queue[StoredMessage] = field(default_factory=lambda: asyncio.Queue(maxsize=1024))


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[str, LiveConnection] = {}
        self._lock = asyncio.Lock()

    async def snapshot_and_register(
        self,
        websocket: WebSocket,
        client_id: str,
        latest_id_provider,
    ) -> tuple[LiveConnection, int]:
        async with self._lock:
            snapshot_id = int(latest_id_provider())
            connection = LiveConnection(
                connection_id=uuid.uuid4().hex,
                client_id=client_id,
                websocket=websocket,
                min_live_id=snapshot_id + 1,
            )
            self._connections[connection.connection_id] = connection
            return connection, snapshot_id

    async def disconnect(self, connection_id: str) -> None:
        async with self._lock:
            self._connections.pop(connection_id, None)

    async def broadcast(self, message: StoredMessage) -> int:
        async with self._lock:
            eligible = [
                connection
                for connection in self._connections.values()
                if message.id >= connection.min_live_id
            ]
            overflow: list[LiveConnection] = []
            delivered = 0
            for connection in eligible:
                if connection.queue.full():
                    overflow.append(connection)
                    continue
                connection.queue.put_nowait(message)
                delivered += 1

            for connection in overflow:
                self._connections.pop(connection.connection_id, None)

        for connection in overflow:
            with suppress(Exception):
                await connection.websocket.close(code=1013, reason="receiver queue overflow")

        return delivered
