from __future__ import annotations

import ipaddress
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Sequence

from rox.core.permissions import PermissionLevel
from rox.core.terminal import ProjectTerminal
from rox.core.tools import Tool


def _safe_public_url(url: str) -> urllib.parse.ParseResult:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("API tool only permits HTTPS URLs.")
    host = parsed.hostname.lower()
    try:
        addr = ipaddress.ip_address(host)
        if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved:
            raise ValueError("API tool refuses private or local IP addresses.")
    except ValueError as exc:
        if "refuses private" in str(exc):
            raise
    allowlist = [x.strip().lower() for x in os.getenv("ROX_API_ALLOWLIST", "api.github.com,api.open-meteo.com,restcountries.com,ai-gateway.vercel.sh").split(",") if x.strip()]
    if allowlist and not any(host == item or host.endswith("." + item) for item in allowlist):
        raise ValueError(f"API host '{host}' is not in ROX_API_ALLOWLIST.")
    return parsed


def api_get(url: str, query: dict[str, Any] | None = None, timeout: int = 12) -> dict[str, Any]:
    parsed = _safe_public_url(url)
    if query:
        params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        for key, value in query.items():
            params[str(key)] = [str(value)]
        parsed = parsed._replace(query=urllib.parse.urlencode(params, doseq=True))
    req = urllib.request.Request(urllib.parse.urlunparse(parsed), headers={"Accept": "application/json", "User-Agent": "ROX/2.0"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=max(1, min(int(timeout), 20))) as response:
            raw = response.read(1_000_000).decode("utf-8", errors="replace")
            content_type = response.headers.get("Content-Type", "")
            if "json" in content_type.lower():
                try:
                    return {"url": urllib.parse.urlunparse(parsed), "status": response.status, "data": json.loads(raw)}
                except json.JSONDecodeError:
                    pass
            return {"url": urllib.parse.urlunparse(parsed), "status": response.status, "text": raw[:20000]}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:2000]
        raise RuntimeError(f"API request failed with HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"API request failed: {exc.reason}") from exc


def _verification_command(
    root: Path,
    command_or_timeout: Sequence[str] | int | None = None,
    timeout: int = 300,
) -> dict[str, object]:
    """Run a bounded command and return machine-readable verification evidence.

    The second positional argument accepts either an argv command (the generic
    internal/test API) or a timeout integer for backward compatibility. When no
    command is supplied, the deterministic repository pytest suite is used.
    """
    if command_or_timeout is None:
        argv = ["python", "-m", "pytest", "-q"]
    elif isinstance(command_or_timeout, int):
        timeout = command_or_timeout
        argv = ["python", "-m", "pytest", "-q"]
    else:
        argv = [str(value) for value in command_or_timeout]
        if not argv:
            raise ValueError("verification command must be non-empty")

    started = __import__("time").monotonic()
    try:
        completed = subprocess.run(
            argv,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(1, min(int(timeout), 600)),
            shell=False,
            check=False,
        )
        return {
            "status": "PASS" if completed.returncode == 0 else "FAIL",
            "command": argv,
            "returncode": completed.returncode,
            "stdout": completed.stdout[-100_000:],
            "stderr": completed.stderr[-100_000:],
            "duration_ms": int((__import__("time").monotonic() - started) * 1000),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "status": "FAIL",
            "command": argv,
            "returncode": 124,
            "stdout": (exc.stdout or "")[-100_000:] if isinstance(exc.stdout, str) else "",
            "stderr": (exc.stderr or "")[-100_000:] if isinstance(exc.stderr, str) else "",
            "duration_ms": int((__import__("time").monotonic() - started) * 1000),
            "timed_out": True,
        }


def install_extended_tools(orchestrator: Any) -> None:
    """Add narrowly scoped tools without changing the core agent architecture."""
    if orchestrator.tools.get("api.get") is None:
        orchestrator.tools.register(Tool("api.get", "Call a public HTTPS JSON API when external current data is actually needed. GET only; use the smallest number of calls.", PermissionLevel.READ_ONLY, api_get, input_schema={"type": "object", "properties": {"url": {"type": "string"}, "query": {"type": "object"}, "timeout": {"type": "integer"}}, "required": ["url"]}, timeout_seconds=20, audit_event="api.get"))

    if orchestrator.tools.get("terminal.run") is None:
        terminal = ProjectTerminal(orchestrator.project.root)
        orchestrator.tools.register(Tool("terminal.run", "Run a controlled argv command in the project root with shell parsing disabled. Use for tests, builds, linters and project commands.", PermissionLevel.EXECUTE, terminal.run, input_schema={"type": "object", "properties": {"command": {"type": "array"}, "timeout": {"type": "integer"}}, "required": ["command"]}, timeout_seconds=600, audit_event="terminal.command_finished"))
        orchestrator.tools.register(Tool("terminal.inspect", "Inspect the terminal execution environment without executing a shell command.", PermissionLevel.READ_ONLY, terminal.inspect, input_schema={"type": "object", "properties": {}}, timeout_seconds=5, audit_event="terminal.environment_inspected"))

    if orchestrator.tools.get("verification.project") is None:
        orchestrator.tools.register(Tool("verification.project", "Run the repository pytest suite and return stdout, stderr, exit code and duration as evidence. This tool has no arbitrary command input.", PermissionLevel.READ_ONLY, lambda timeout=300: _verification_command(orchestrator.project.root, timeout), input_schema={"type": "object", "properties": {"timeout": {"type": "integer"}}}, timeout_seconds=600, audit_event="verification.project"))

    adapter = getattr(orchestrator, "adapter", None)
    if adapter is not None and hasattr(adapter, "create_primitive") and orchestrator.tools.get("scene.create_primitive") is None:
        orchestrator.tools.register(Tool("scene.create_primitive", "Create a real primitive 3D object in the connected simulator scene. Supported shapes are box, sphere, cylinder and capsule.", PermissionLevel.MODIFY, adapter.create_primitive, input_schema={"type": "object", "properties": {"name": {"type": "string"}, "shape": {"type": "string"}, "position": {"type": "array"}, "scale": {"type": "array"}, "color": {"type": "array"}}, "required": ["shape"]}, timeout_seconds=20, audit_event="scene.primitive_created"))

    if adapter is not None and hasattr(adapter, "scene_nodes") and orchestrator.tools.get("scene.list_nodes") is None:
        orchestrator.tools.register(Tool("scene.list_nodes", "Inspect the connected simulator scene graph before changing 3D content.", PermissionLevel.READ_ONLY, adapter.scene_nodes, input_schema={"type": "object", "properties": {}}, timeout_seconds=15, audit_event="scene.nodes_listed"))
