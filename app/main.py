from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
import json
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.concurrency import run_in_threadpool

from .config import Settings
from .models import StoredMessage
from .realtime import ConnectionManager, LiveConnection
from .storage import EventStore


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    store = EventStore(settings.sqlite_path)
    manager = ConnectionManager()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await run_in_threadpool(store.initialize)
        app.state.settings = settings
        app.state.store = store
        app.state.manager = manager
        yield

    app = FastAPI(
        title="WithAgent Central Notify",
        version="0.1.0",
        lifespan=lifespan,
    )

    def authorize_publish(authorization: str | None) -> None:
        expected = f"Bearer {settings.publish_token}"
        if authorization != expected:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")

    def normalize_message(raw: Any, event_key_override: str | None = None) -> tuple[Any, str | None]:
        inline_event_key = None
        payload = raw
        if (
            isinstance(raw, dict)
            and "payload" in raw
            and set(raw.keys()).issubset({"event_key", "payload"})
        ):
            inline_event_key = raw.get("event_key")
            payload = raw["payload"]

        if inline_event_key and event_key_override and inline_event_key != event_key_override:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="event_key conflict between request header and body",
            )

        return payload, event_key_override or inline_event_key

    async def read_json_body(request: Request) -> Any:
        try:
            return await request.json()
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid JSON body: {exc.msg}",
            ) from exc

    def serialize_message(message: StoredMessage) -> dict[str, Any]:
        return message.to_dict()

    async def persist_and_broadcast(payload: Any, event_key: str | None) -> tuple[StoredMessage, bool, int]:
        message, duplicate = await run_in_threadpool(store.insert_message, payload, event_key)
        delivered_to = 0
        if not duplicate:
            delivered_to = await manager.broadcast(message)
        return message, duplicate, delivered_to

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/publish")
    async def publish(
        request: Request,
        authorization: str | None = Header(default=None),
        x_event_key: str | None = Header(default=None, alias="X-Event-Key"),
    ) -> dict[str, Any]:
        authorize_publish(authorization)
        raw = await read_json_body(request)
        payload, event_key = normalize_message(raw, x_event_key)
        message, duplicate, delivered_to = await persist_and_broadcast(payload, event_key)
        return {
            "ok": True,
            "duplicate": duplicate,
            "delivered_to": delivered_to,
            "message": serialize_message(message),
        }

    @app.websocket("/ws")
    async def websocket_stream(
        websocket: WebSocket,
        client_id: str = Query(..., min_length=1),
        token: str = Query(..., min_length=1),
        since_id: int = Query(default=0, ge=0),
    ) -> None:
        if token != settings.subscribe_token:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        await websocket.accept()
        connection, snapshot_id = await manager.snapshot_and_register(
            websocket=websocket,
            client_id=client_id,
            latest_id_provider=store.latest_id,
        )

        try:
            history = await run_in_threadpool(store.fetch_since, since_id, snapshot_id)
            for message in history:
                await websocket.send_json(serialize_message(message))
            await stream_live_messages(websocket, connection)
        except WebSocketDisconnect:
            pass
        finally:
            await manager.disconnect(connection.connection_id)

    async def stream_live_messages(websocket: WebSocket, connection: LiveConnection) -> None:
        while True:
            receive_task = asyncio.create_task(websocket.receive())
            queue_task = asyncio.create_task(connection.queue.get())

            done, pending = await asyncio.wait(
                {receive_task, queue_task},
                return_when=asyncio.FIRST_COMPLETED,
            )

            for task in pending:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

            if receive_task in done:
                message = receive_task.result()
                if message["type"] == "websocket.disconnect":
                    break
                continue

            envelope = queue_task.result()
            await websocket.send_json(serialize_message(envelope))

    return app


app = create_app()
