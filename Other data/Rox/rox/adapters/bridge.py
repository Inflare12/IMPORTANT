from __future__ import annotations

import json
import socket
from dataclasses import dataclass
from typing import Any

@dataclass
class BridgeResponse:
    ok: bool
    payload: dict[str, Any]
    error: str | None = None

class JsonLineBridge:
    """Versioned request/response transport for simulator bridges.

    The simulator remains authoritative for state; ROX only sends typed commands.
    """

    PROTOCOL_VERSION = 1

    def __init__(self, host: str = "127.0.0.1", port: int = 5127, timeout: float = 3.0):
        self.host, self.port, self.timeout = host, port, timeout

    def request(self, method: str, params: dict[str, Any] | None = None) -> BridgeResponse:
        body = {
            "version": self.PROTOCOL_VERSION,
            "id": 1,
            "method": method,
            "params": params or {},
        }
        with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
            sock.sendall((json.dumps(body, sort_keys=True) + "\n").encode("utf-8"))
            file = sock.makefile("rb")
            raw = file.readline(1024 * 1024)
        if not raw:
            return BridgeResponse(False, {}, "Bridge closed without a response.")
        response = json.loads(raw.decode("utf-8"))
        if response.get("version") != self.PROTOCOL_VERSION:
            return BridgeResponse(False, {}, "Bridge protocol version mismatch.")
        return BridgeResponse(bool(response.get("ok")), response.get("payload", {}), response.get("error"))
