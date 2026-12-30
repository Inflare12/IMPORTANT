from __future__ import annotations

from dataclasses import dataclass,asdict,field
from pathlib import Path
from typing import Any
import json
from uuid import uuid4

@dataclass
class ModelRecord:
    name:str
    artifact:str
    version:str="1"
    metadata:dict[str,Any]=field(default_factory=dict)
    id:str=field(default_factory=lambda:uuid4().hex)

class ModelRegistry:
    def __init__(self,project_root:Path):
        self.path=project_root.resolve()/".rox"/"models.json"
        self.path.parent.mkdir(parents=True,exist_ok=True)
    def register(self,name:str,artifact:str,version:str="1",metadata:dict[str,Any]|None=None)->ModelRecord:
        record=ModelRecord(name,artifact,version,metadata or {})
        rows=self.list(); rows.append(record)
        self.path.write_text(json.dumps([asdict(x) for x in rows],indent=2),encoding="utf-8")
        return record
    def list(self)->list[ModelRecord]:
        if not self.path.exists(): return []
        return [ModelRecord(**x) for x in json.loads(self.path.read_text(encoding="utf-8"))]
    def get(self,model_id:str)->ModelRecord:
        for item in self.list():
            if item.id==model_id: return item
        raise KeyError(model_id)
