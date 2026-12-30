from __future__ import annotations

from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class DeploymentArtifact:
    model: str
    version: str
    target: str
    metadata: dict[str,Any]

class DeploymentManager:
    """Deployment boundary. Physical/production targets require explicit authorization."""

    def prepare(self, model:str,version:str,target:str,metadata:dict[str,Any]|None=None)->DeploymentArtifact:
        if not model or not version or not target:
            raise ValueError("Model, version and target are required.")
        return DeploymentArtifact(model,version,target,metadata or {})

    def deploy(self,artifact:DeploymentArtifact,authorized:bool=False)->dict[str,Any]:
        if not authorized:
            raise PermissionError("Deployment requires explicit authorization.")
        return {"status":"prepared_for_external_executor","artifact":artifact.model,"version":artifact.version,"target":artifact.target}
