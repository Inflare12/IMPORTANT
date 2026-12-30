from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


class LocalLoxyRuntime:
    """Own the local LOXY runtime lifecycle for the ROX desktop app.

    ROX starts the local Ollama service automatically when the executable
    launches. The model is then warmed in the background so the first user
    request does not have to pay the model-load cost. Ollama remains an
    implementation detail; the UI never asks the user to start it manually.
    """

    def __init__(self, model: str | None = None, host: str | None = None) -> None:
        self.model = model or os.getenv("ROX_LOXY_MODEL") or os.getenv("ROX_LOCAL_MODEL") or "qwen3:0.6b"
        configured_url = host or os.getenv("ROX_LOXY_URL") or os.getenv("ROX_LOCAL_AI_URL") or "http://127.0.0.1:11434/v1"
        self.base_url = configured_url.rstrip("/")
        self.api_url = self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url
        self.timeout_seconds = float(os.getenv("ROX_LOXY_STARTUP_TIMEOUT", "30"))
        self.auto_pull = os.getenv("ROX_LOXY_AUTO_PULL", "1").strip().lower() not in {"0", "false", "no", "off"}
        self.process: subprocess.Popen | None = None
        self.state = "starting"
        self.error = ""
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def local(self) -> bool:
        return self.api_url.startswith(("http://127.0.0.1", "http://localhost", "http://[::1]"))

    @property
    def ready(self) -> bool:
        return self.state == "ready"

    def start_async(self) -> None:
        if not self.local or os.getenv("ROX_USE_LOCAL_LOXY", "1").strip().lower() in {"0", "false", "no", "off"}:
            self.state = "external"
            return
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self.state = "starting"
            self.error = ""
            self._thread = threading.Thread(target=self._bootstrap, name="rox-loxy-runtime", daemon=True)
            self._thread.start()

    def _bootstrap(self) -> None:
        try:
            if not self._wait_for_api(1.0):
                self._start_ollama()
                if not self._wait_for_api(self.timeout_seconds):
                    raise RuntimeError("Ollama did not become ready before the startup timeout.")

            if not self._model_installed():
                if not self.auto_pull:
                    raise RuntimeError(f"LOXY model '{self.model}' is not installed.")
                self.state = "downloading"
                self._pull_model()
                if not self._model_installed():
                    raise RuntimeError(f"LOXY model '{self.model}' could not be installed.")

            self.state = "warming"
            self._warm_model()
            self.state = "ready"
        except Exception as exc:
            self.state = "error"
            self.error = str(exc)

    def _start_ollama(self) -> None:
        executable = self._find_ollama()
        if executable is None:
            raise RuntimeError(
                "Ollama is not installed or is not on PATH. Install Ollama once; ROX will start it automatically after that."
            )

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.process = subprocess.Popen(
            [str(executable), "serve"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )

    @staticmethod
    def _find_ollama() -> Path | None:
        found = shutil.which("ollama")
        if found:
            return Path(found)
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
            Path(os.environ.get("PROGRAMFILES", "")) / "Ollama" / "ollama.exe",
            Path(os.environ.get("ProgramW6432", "")) / "Ollama" / "ollama.exe",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        return None

    def _wait_for_api(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                request = urllib.request.Request(self.api_url + "/api/tags", method="GET")
                with urllib.request.urlopen(request, timeout=1.5) as response:
                    if 200 <= response.status < 300:
                        return True
            except (OSError, urllib.error.URLError):
                time.sleep(0.25)
        return False

    def _model_installed(self) -> bool:
        request = urllib.request.Request(self.api_url + "/api/tags", method="GET")
        with urllib.request.urlopen(request, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
        wanted = self.model.strip()
        return any(str(item.get("name", "")).strip() == wanted for item in data.get("models", []))

    def _pull_model(self) -> None:
        executable = self._find_ollama()
        if executable is None:
            raise RuntimeError("Ollama executable disappeared while starting LOXY.")
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(
            [str(executable), "pull", self.model],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=1800,
            creationflags=creationflags,
            check=False,
        )
        if result.returncode != 0:
            detail = (result.stderr or "").strip()
            raise RuntimeError(f"Ollama could not pull '{self.model}'. {detail}".strip())

    def _warm_model(self) -> None:
        payload = {
            "model": self.model,
            "prompt": "Reply with READY.",
            "stream": False,
            "keep_alive": "10m",
            "options": {"temperature": 0},
        }
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(
            self.api_url + "/api/generate",
            data=raw,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=180) as response:
            response.read()
