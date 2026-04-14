from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        publish_token="publish-token",
        subscribe_token="subscribe-token",
        sqlite_path=tmp_path / "withagent-test.db",
        app_host="127.0.0.1",
        app_port=8000,
    )
    return TestClient(create_app(settings))


def auth_headers() -> dict[str, str]:
    return {"Authorization": "Bearer publish-token"}


def test_publish_accepts_raw_json(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        response = client.post(
            "/publish",
            headers=auth_headers(),
            json={"title": "Agent", "message": "build done"},
        )

    assert response.status_code == 200
    data = response.json()
    assert data["duplicate"] is False
    assert data["delivered_to"] == 0
    assert data["message"]["id"] == 1
    assert data["message"]["payload"]["title"] == "Agent"


def test_duplicate_event_key_returns_existing_message(tmp_path: Path) -> None:
    headers = auth_headers() | {"X-Event-Key": "job-42"}

    with make_client(tmp_path) as client:
        first = client.post("/publish", headers=headers, json={"message": "first"})
        second = client.post("/publish", headers=headers, json={"message": "second"})

    assert first.status_code == 200
    assert second.status_code == 200
    second_payload = second.json()
    assert second_payload["duplicate"] is True
    assert second_payload["message"]["id"] == 1
    assert second_payload["message"]["payload"]["message"] == "first"


def test_websocket_replays_history_and_streams_live_messages(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        first = client.post("/publish", headers=auth_headers(), json={"message": "first"}).json()
        second = client.post("/publish", headers=auth_headers(), json={"message": "second"}).json()

        with client.websocket_connect("/ws?client_id=macbook&token=subscribe-token&since_id=1") as websocket:
            replay = websocket.receive_json()
            assert replay["id"] == second["message"]["id"]
            assert replay["payload"]["message"] == "second"

            third = client.post("/publish", headers=auth_headers(), json={"message": "third"}).json()
            live = websocket.receive_json()
            assert live["id"] == third["message"]["id"]
            assert live["payload"]["message"] == "third"

    assert first["message"]["id"] == 1
