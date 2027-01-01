"""Exercise the upstream streaming client against a local protocol fixture."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread

import pytest

from rox.ai.base import AIRequest
from .assistant import VtuberProvider


def test_upstream_streaming_interface(monkeypatch):
    pytest.importorskip("openai")
    pytest.importorskip("loguru")
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            chunk = {"id": "fixture", "object": "chat.completion.chunk", "created": 1,
                     "model": "fixture", "choices": [{"index": 0, "delta": {"content": '{"task":"inspect"}'},
                                                      "finish_reason": None}]}
            body = ("data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("ROX_LLM_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    monkeypatch.setenv("ROX_LLM_API_KEY", "fixture")
    try:
        response = VtuberProvider().generate(AIRequest(task="reasoning", prompt="inspect", model="fixture"))
        assert json.loads(response.text) == {"task": "inspect"}
        assert requests[0]["stream"] and requests[0]["model"] == "fixture"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
