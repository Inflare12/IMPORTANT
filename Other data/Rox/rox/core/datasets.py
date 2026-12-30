from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any
import json
from uuid import uuid4

@dataclass
class DatasetRecord:
    name:str
    root:str
    version:str="1"
    metadata:dict[str,Any]=field(default_factory=dict)
    id:str=field(default_factory=lambda:uuid4().hex)

class DatasetRegistry:
    def __init__(self,project_root:Path):
        self.path=project_root.resolve()/".rox"/"datasets.json"
        self.path.parent.mkdir(parents=True,exist_ok=True)
    def register(self,name:str,root:str,version:str="1",metadata:dict[str,Any]|None=None)->DatasetRecord:
        record=DatasetRecord(name,root,version,metadata or {})
        rows=self.list(); rows.append(record)
        self.path.write_text(json.dumps([asdict(x) for x in rows],indent=2),encoding="utf-8")
        return record
    def list(self)->list[DatasetRecord]:
        if not self.path.exists(): return []
        return [DatasetRecord(**x) for x in json.loads(self.path.read_text(encoding="utf-8"))]
    def inspect(self,root:str)->dict[str,Any]:
        p=Path(root).expanduser().resolve()
        files=sum(1 for x in p.rglob("*") if x.is_file()) if p.exists() else 0
        return {"root":str(p),"exists":p.exists(),"files":files}
