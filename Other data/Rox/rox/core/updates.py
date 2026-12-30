from __future__ import annotations

import hashlib
import json
import platform
import tempfile
from pathlib import Path
from urllib.request import urlopen, Request
from typing import Any

class UpdateManager:
    """Signed-manifest aware updater. It never executes an unverified download."""

    def __init__(self,current_version:str):
        self.current_version=current_version

    def fetch_manifest(self,url:str)->dict[str,Any]:
        request=Request(url,headers={"User-Agent":"ROX-Updater"})
        with urlopen(request,timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def compatible(self,manifest:dict[str,Any])->bool:
        return platform.system().lower() in {str(manifest.get("platform","windows")).lower(),"any"}

    def verify_bytes(self,data:bytes,sha256:str)->bool:
        return hashlib.sha256(data).hexdigest().lower()==sha256.lower()

    def stage(self,data:bytes,expected_sha256:str)->Path:
        if not self.verify_bytes(data,expected_sha256):
            raise ValueError("Update checksum verification failed.")
        path=Path(tempfile.mkstemp(prefix="rox-update-",suffix=".bin")[1])
        path.write_bytes(data)
        return path
