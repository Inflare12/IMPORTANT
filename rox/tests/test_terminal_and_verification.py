from pathlib import Path

from rox.core.terminal import ProjectTerminal
from rox.core.extended_tools import _verification_command


def test_terminal_runs_argv_without_shell(tmp_path: Path):
    result = ProjectTerminal(tmp_path).run(["python", "-c", "print('rox-ok')"])
    assert result["ok"] is True
    assert result["returncode"] == 0
    assert "rox-ok" in result["stdout"]


def test_terminal_rejects_empty_command(tmp_path: Path):
    try:
        ProjectTerminal(tmp_path).run([])
    except ValueError as exc:
        assert "non-empty" in str(exc)
    else:
        raise AssertionError("empty commands must be rejected")


def test_project_verification_returns_evidence(tmp_path: Path):
    result = _verification_command(tmp_path, ["python", "-c", "print('verification-ok')"])
    assert result["status"] == "PASS"
    assert result["returncode"] == 0
    assert "verification-ok" in result["stdout"]
