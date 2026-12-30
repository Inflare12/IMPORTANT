from pathlib import Path
import subprocess

import pytest

from rox.core.git import GitWorkspace


def git_init(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)


def test_git_workspace_reads_status(tmp_path: Path) -> None:
    git_init(tmp_path)
    (tmp_path / "robot.gd").write_text("extends Node\n", encoding="utf-8")
    git = GitWorkspace(tmp_path)
    assert git.is_repository()
    status = git.status()
    assert "robot.gd" in status


def test_git_workspace_rejects_unsafe_checkout_ref(tmp_path: Path) -> None:
    git_init(tmp_path)
    git = GitWorkspace(tmp_path)
    with pytest.raises(ValueError):
        git.checkout("../../main")


def test_git_workspace_does_not_shell_out(tmp_path: Path) -> None:
    git_init(tmp_path)
    git = GitWorkspace(tmp_path)
    with pytest.raises(ValueError):
        git.checkout("main; touch PWNED")
    assert not (tmp_path / "PWNED").exists()


def test_git_log_limit_is_bounded(tmp_path: Path) -> None:
    git_init(tmp_path)
    git = GitWorkspace(tmp_path)
    with pytest.raises(ValueError):
        git.log(101)
