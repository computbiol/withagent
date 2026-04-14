#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import shlex
import subprocess
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import websockets


DEFAULT_STATE_PATH = Path.home() / "Library/Application Support/withagent-notify/state.json"
LAUNCH_TMUX_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "launch_any_tmux.sh"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Receive WithAgent messages and display macOS notifications.")
    parser.add_argument("--ws-url", default=os.getenv("WITHAGENT_WS_URL"), help="Base WebSocket URL, for example ws://127.0.0.1:8000/ws")
    parser.add_argument("--client-id", default=os.getenv("WITHAGENT_CLIENT_ID", "macbook"), help="Client identifier stored on the server side")
    parser.add_argument("--server-name", default=os.getenv("WITHAGENT_SERVER_NAME"), help="SSH target used by the click action when tmux_target is present")
    parser.add_argument("--subscribe-token", default=os.getenv("WITHAGENT_SUBSCRIBE_TOKEN"), help="WebSocket subscribe token")
    parser.add_argument("--state-path", default=os.getenv("WITHAGENT_STATE_PATH", str(DEFAULT_STATE_PATH)), help="Path used to persist the last processed message id")
    parser.add_argument("--reconnect-delay", type=float, default=float(os.getenv("WITHAGENT_RECONNECT_DELAY", "3")), help="Seconds to wait before reconnecting")
    return parser.parse_args()


def require_args(args: argparse.Namespace) -> None:
    missing = []
    if not args.ws_url:
        missing.append("--ws-url or WITHAGENT_WS_URL")
    if not args.subscribe_token:
        missing.append("--subscribe-token or WITHAGENT_SUBSCRIBE_TOKEN")
    if missing:
        raise SystemExit(f"Missing required settings: {', '.join(missing)}")


def load_state(path: Path) -> int:
    if not path.exists():
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return int(data.get("last_id", 0))
    except Exception:
        return 0


def save_state(path: Path, last_id: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps({"last_id": last_id}), encoding="utf-8")
    tmp_path.replace(path)


def build_url(base_ws_url: str, client_id: str, token: str, since_id: int) -> str:
    parts = urlsplit(base_ws_url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["client_id"] = client_id
    query["token"] = token
    query["since_id"] = str(since_id)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def notification_fields(payload: Any) -> tuple[str, str, str | None]:
    if isinstance(payload, dict):
        title = str(payload.get("title") or payload.get("summary") or "WithAgent")
        message = payload.get("message") or payload.get("body") or payload.get("text")
        if message is None:
            message = compact_json(payload)
        else:
            message = str(message)
        open_target = payload.get("open") or payload.get("url") or payload.get("jump_url")
        return title, message, str(open_target) if open_target else None
    return "WithAgent", compact_json(payload), None


def build_execute_command(payload: Any, server_name: str | None) -> str | None:
    if not server_name or not isinstance(payload, dict):
        return None

    tmux_target = payload.get("tmux_target")
    if tmux_target is None:
        return None

    return " ".join(
        [
            shlex.quote(str(LAUNCH_TMUX_SCRIPT)),
            "--server_name",
            shlex.quote(str(server_name)),
            "--tmux_target",
            shlex.quote(str(tmux_target)),
        ]
    )


def notify(title: str, message: str, open_target: str | None, execute_command: str | None) -> None:
    command = [
        "terminal-notifier",
        "-title",
        title,
        "-message",
        message,
    ]
    if execute_command:
        command.extend(["-execute", execute_command])
    elif open_target:
        command.extend(["-open", open_target])
    subprocess.run(command, check=False)


async def run_receiver(args: argparse.Namespace) -> None:
    state_path = Path(args.state_path).expanduser()
    last_id = load_state(state_path)

    while True:
        ws_url = build_url(args.ws_url, args.client_id, args.subscribe_token, last_id)
        try:
            async with websockets.connect(ws_url, ping_interval=20, ping_timeout=20) as websocket:
                async for raw in websocket:
                    envelope = json.loads(raw)
                    payload = envelope.get("payload")
                    title, message, open_target = notification_fields(payload)
                    execute_command = build_execute_command(payload, args.server_name)
                    notify(title, message, open_target, execute_command)
                    last_id = int(envelope["id"])
                    save_state(state_path, last_id)
                    print(f"delivered message {last_id}")
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            print(f"receiver disconnected: {exc}")
            await asyncio.sleep(args.reconnect_delay)


def main() -> None:
    args = parse_args()
    require_args(args)
    asyncio.run(run_receiver(args))


if __name__ == "__main__":
    main()
