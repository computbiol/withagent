from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

JsonValue = Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(slots=True)
class StoredMessage:
    id: int
    event_key: str | None
    payload: JsonValue
    created_at: str

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "id": self.id,
            "event_key": self.event_key,
            "payload": self.payload,
            "created_at": self.created_at,
        }
