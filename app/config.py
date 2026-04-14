from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


@dataclass(slots=True)
class Settings:
    publish_token: str
    subscribe_token: str
    sqlite_path: Path
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "info"

    @classmethod
    def from_env(cls) -> "Settings":
        publish_token = os.getenv("PUBLISH_TOKEN", "change-me-publish-token")
        subscribe_token = os.getenv("SUBSCRIBE_TOKEN", publish_token)
        sqlite_path = Path(os.getenv("SQLITE_PATH", "/data/withagent.db"))
        app_host = os.getenv("APP_HOST", "0.0.0.0")
        app_port = int(os.getenv("APP_PORT", "8000"))
        log_level = os.getenv("LOG_LEVEL", "info")
        return cls(
            publish_token=publish_token,
            subscribe_token=subscribe_token,
            sqlite_path=sqlite_path,
            app_host=app_host,
            app_port=app_port,
            log_level=log_level,
        )
