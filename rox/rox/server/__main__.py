from __future__ import annotations

import os
from pathlib import Path

from rox.server.http import ROXAPI, serve
from rox.server.migrations import run_migrations


def main() -> None:
    path = Path(os.environ.get("ROX_SERVER_DB", str(Path.home() / ".rox" / "server.db")))
    secret = os.environ.get("STRIPE_WEBHOOK_SECRET") or None
    host = os.environ.get("ROX_SERVER_HOST", "0.0.0.0")
    port = int(os.environ.get("ROX_SERVER_PORT", os.environ.get("PORT", "8765")))
    run_migrations(path)
    serve(ROXAPI(path, secret), host, port)


if __name__ == "__main__":
    main()
