"""Local simulation client. Coordinates are metres in the chassis frame."""
from __future__ import annotations

import json
import socket
from typing import Any


class SimulationClient:
    def __init__(self, port: int = 5128, timeout: float = 5.0):
        self.socket = socket.create_connection(("127.0.0.1", port), timeout)
        self.stream = self.socket.makefile("rwb")

    def request(self, op: str, **fields: Any) -> dict:
        self.stream.write((json.dumps({"op": op, **fields}, allow_nan=False) + "\n").encode())
        self.stream.flush()
        line = self.stream.readline(16 * 1024 * 1024)
        if not line:
            raise ConnectionError("ROX simulation disconnected.")
        result = json.loads(line)
        if "error" in result:
            raise RuntimeError(result["error"])
        return result

    def close(self):
        self.stream.close()
        self.socket.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
