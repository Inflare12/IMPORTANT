from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

import rox.core.orchestrator as orchestrator_module
from rox.ai.local_loxy import LocalLoxyClient
from rox.ai.local_runtime import LocalLoxyRuntime
from rox.core.orchestrator import Orchestrator
from rox.server.http import ROXAPI, serve
from rox.ui.overlay import OverlayBar
from rox.ui.theme import apply
from rox.ui.hardened_workspace import HardenedWorkspaceWindow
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
    app.setApplicationVersion("1.3.0")
    apply(app)
    keep_awake()

    # LOXY is part of the ROX desktop startup lifecycle. Training remains in
    # Rox-AI; this application only starts and consumes the deployed runtime.
    use_local_loxy = os.getenv("ROX_USE_LOCAL_LOXY", "1").strip().lower() not in {"0", "false", "no", "off"}
    loxy_runtime: LocalLoxyRuntime | None = None
    if use_local_loxy:
        orchestrator_module.CloudLoxyClient = LocalLoxyClient
        loxy_runtime = LocalLoxyRuntime()
        loxy_runtime.start_async()

    project_root = Path(os.environ.get("ROX_PROJECT_ROOT", Path.cwd())).expanduser().resolve()
    orchestrator = Orchestrator(project_root=project_root)

    try:
        api = ROXAPI(
            Path.home() / ".rox" / "server.db",
            os.environ.get("ROX_BILLING_WEBHOOK_SECRET", "").encode() or None,
        )
        threading.Thread(
            target=serve,
            args=(api, "127.0.0.1", 8765),
            daemon=True,
            name="rox-local-api",
        ).start()
    except OSError:
        pass

    overlay = OverlayBar(orchestrator)
    workspace = HardenedWorkspaceWindow(orchestrator, overlay)
    overlay.hide()
    workspace.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
