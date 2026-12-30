from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

@dataclass
class MetricSeries:
    name: str
    values: list[float] = field(default_factory=list)

class Observability:
    def __init__(self, project_root:Path):
        self.path=project_root.resolve()/".rox"/"observability.jsonl"
        self.path.parent.mkdir(parents=True,exist_ok=True)
    def record(self,name:str,value:float,metadata:dict[str,Any]|None=None)->None:
        with self.path.open("a",encoding="utf-8") as fh:
            fh.write(json.dumps({"name":name,"value":float(value),"metadata":metadata or {},"time":time.time()},sort_keys=True)+"\n")
    def recent(self,limit:int=500)->list[dict[str,Any]]:
        if not self.path.exists(): return []
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines()[-limit:]]
