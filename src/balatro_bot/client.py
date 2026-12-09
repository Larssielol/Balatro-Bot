"""Minimale client voor de BalatroBot JSON-RPC 2.0 API.

BalatroBot is een mod die het spel bestuurbaar maakt via HTTP op poort 12346.
We gebruiken alleen de standaardbibliotheek, zodat de bot zonder extra pakketten draait.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

GameState = dict[str, Any]

DECKS = (
    "RED", "BLUE", "YELLOW", "GREEN", "BLACK", "MAGIC", "NEBULA", "GHOST",
    "ABANDONED", "CHECKERED", "ZODIAC", "PAINTED", "ANAGLYPH", "PLASMA", "ERRATIC",
)
STAKES = ("WHITE", "RED", "GREEN", "BLACK", "BLUE", "PURPLE", "ORANGE", "GOLD")


class APIError(Exception):
    """Foutmelding die de BalatroBot-mod teruggeeft (bijv. INVALID_STATE)."""

    def __init__(self, name: str, message: str, code: int):
        self.name = name
        self.message = message
        self.code = code
        super().__init__(f"{name}: {message}")


class Client(Protocol):
    def call(self, method: str, params: dict[str, Any] | None = None) -> Any: ...


@dataclass
class BalatroClient:
    host: str = "127.0.0.1"
    port: int = 12346
    timeout: float = 60.0
    _request_id: int = field(default=0, init=False, repr=False)

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self._request_id += 1
        payload = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params or {},
            "id": self._request_id,
        }
        req = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read())
        if "error" in data:
            err = data["error"]
            raise APIError(
                name=(err.get("data") or {}).get("name", "UNKNOWN"),
                message=err.get("message", ""),
                code=err.get("code", 0),
            )
        return data["result"]

    def health(self) -> bool:
        try:
            return self.call("health").get("status") == "ok"
        except (urllib.error.URLError, OSError, APIError):
            return False
