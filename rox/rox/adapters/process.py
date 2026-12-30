from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any
from rox.adapters.base import AdapterStatus, SimulatorAdapter

class ProcessSimulatorAdapter(SimulatorAdapter):
    """Generic CLI adapter used for simulator families without a native protocol yet.

    It provides safe lifecycle/inspection while refusing to fabricate robot state.
    """
    def __init__(self,project_root:Path,binary:str|None=None,args:list[str]|None=None):
        self.project_root=project_root.resolve()
        self.binary=binary
        self.args=args or []
        self.process:subprocess.Popen[str]|None=None
    def connect(self)->AdapterStatus:
        if not self.binary: return AdapterStatus(False,self.name,"No executable configured.")
        return AdapterStatus(bool(shutil.which(self.binary) or Path(self.binary).exists()), self.name, "Executable available." if (shutil.which(self.binary) or Path(self.binary).exists()) else "Executable unavailable.")
    def disconnect(self)->None: self.stop()
    def inspect(self)->dict[str,Any]:
        return {"adapter":self.name,"binary":self.binary,"running":self.is_running(),"root":str(self.project_root)}
    def reset(self)->None: raise NotImplementedError("Reset requires a simulator-specific bridge.")
    def start(self)->None:
        status=self.connect()
        if not status.connected: raise RuntimeError(status.details or "Simulator executable unavailable.")
        if self.is_running(): return
        self.process=subprocess.Popen([self.binary,*self.args],cwd=self.project_root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    def stop(self) -> None:
        process = self.process
        self.process = None
        if process is None: return
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    def step(self)->dict[str,Any]: raise NotImplementedError("Step requires a simulator bridge.")
    def observe(self)->dict[str,Any]: return self.inspect()
    def state(self)->dict[str,Any]: return {"running":self.is_running()}
    def metrics(self)->dict[str,float]: raise NotImplementedError("Metrics require measured simulator output.")
    def run_experiment(self,config): raise NotImplementedError("Experiment execution requires simulator semantics.")
    def verify(self,requirements): raise NotImplementedError("Verification requires measured metrics.")
    def is_running(self)->bool: return self.process is not None and self.process.poll() is None
