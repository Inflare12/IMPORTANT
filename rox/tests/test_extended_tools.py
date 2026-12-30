from pathlib import Path
import inspect

from rox.core.extended_tools import install_extended_tools
from rox.core.orchestrator import Orchestrator
from rox.core.permissions import PermissionLevel


def test_extended_tools_register_real_execution_capabilities(tmp_path: Path):
    orchestrator = Orchestrator(tmp_path)
    install_extended_tools(orchestrator)
    assert orchestrator.tools.get("terminal.run") is not None
    assert orchestrator.tools.get("terminal.inspect") is not None
    verification = orchestrator.tools.get("verification.project")
    assert verification is not None
    assert verification.permission is PermissionLevel.READ_ONLY
    assert "command" not in inspect.signature(verification.handler).parameters
