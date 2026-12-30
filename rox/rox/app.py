from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

import rox.core.orchestrator as orchestrator_module
from rox.ai.local_loxy import LocalLoxyClient
from rox.ai.local_runtime import LocalLoxyRuntime
from rox.core.extended_tools import install_extended_tools
from rox.core.orchestrator import Orchestrator
from rox.server.http import ROXAPI, serve
from rox.ui.overlay import OverlayBar
from rox.ui.theme import apply
from rox.ui.workspace_v2 import ROXWorkspaceV2
from rox.ui.ai_control import AIControlDock
from rox.platform.power import keep_awake


def _handle_exception(exc_type, exc_value, exc_traceback) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    message = f"{exc_value.__class__.__name__}: {exc_value}"
    app = QApplication.instance()
    if app is not None:
        QMessageBox.critical(None, "ROX could not start", message)
    else:
        sys.__excepthook__(exc_type, exc_value, exc_traceback)


def main() -> int:
    sys.excepthook = _handle_exception
    app = QApplication(sys.argv)
    app.setApplicationName("ROX")
    app.setOrganizationName("ROX")
    app.setApplicationVersion("2.1.1")
    apply(app)
    keep_awake()

    use_local_loxy = os.getenv("ROX_USE_LOCAL_LOXY", "0").strip().lower() in {"1", "true", "yes", "on"}
    loxy_runtime: LocalLoxyRuntime | None = None
    if use_local_loxy:
        orchestrator_module.CloudLoxyClient = LocalLoxyClient
        loxy_runtime = LocalLoxyRuntime()
        loxy_runtime.start_async()

    project_root = Path(os.environ.get("ROX_PROJECT_ROOT", Path.cwd())).expanduser().resolve()
    orchestrator = Orchestrator(project_root=project_root)
    install_extended_tools(orchestrator)

    try:
        db_path = Path(os.environ.get("ROX_SERVER_DB", str(Path.home() / ".rox" / "server.db")))
        secret = os.environ.get("STRIPE_WEBHOOK_SECRET") or None
        api = ROXAPI(db_path, secret)
        threading.Thread(
            target=serve,
            args=(api, os.environ.get("ROX_SERVER_HOST", "127.0.0.1"), int(os.environ.get("ROX_SERVER_PORT", "8765"))),
            daemon=True,
            name="rox-local-api",
        ).start()
    except OSError:
        pass

    overlay = OverlayBar(orchestrator)
    workspace = ROXWorkspaceV2(orchestrator, overlay)
    overlay.hide()
    workspace.show()

    controls = AIControlDock(workspace, loxy_runtime)
    workspace.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, controls)
    controls.raise_()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
