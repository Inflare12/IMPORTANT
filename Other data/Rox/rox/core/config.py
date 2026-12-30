from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

@dataclass
class ROXConfig:
    project_root: str
    api_url: str = ""
    ai_mode: str = "cloud"
    telemetry: bool = False
    update_channel: str = "stable"

    @classmethod
    def load(cls, path: Path, project_root: Path) -> "ROXConfig":
        if not path.exists():
            return cls(str(project_root))
        data=json.loads(path.read_text(encoding="utf-8"))
        return cls(project_root=str(data.get("project_root",project_root)),api_url=str(data.get("api_url","")),
                   ai_mode=str(data.get("ai_mode","cloud")),telemetry=bool(data.get("telemetry",False)),
                   update_channel=str(data.get("update_channel","stable")))

    def save(self,path: Path)->None:
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(asdict(self),indent=2,sort_keys=True),encoding="utf-8")
