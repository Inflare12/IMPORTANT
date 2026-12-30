from __future__ import annotations

import os
from pathlib import Path
from rox.server.http import ROXAPI, serve

def main() -> None:
    path=Path(os.environ.get("ROX_SERVER_DB", str(Path.home()/".rox"/"server.db")))
    secret=os.environ.get("ROX_BILLING_WEBHOOK_SECRET","").encode() or None
    serve(ROXAPI(path,secret),os.environ.get("ROX_SERVER_HOST","127.0.0.1"),int(os.environ.get("ROX_SERVER_PORT","8765")))

if __name__=="__main__":
    main()
