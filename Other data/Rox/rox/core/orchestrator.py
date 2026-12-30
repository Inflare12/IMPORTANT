from __future__ import annotations

from pathlib import Path
import os

from rox.adapters.base import SimulatorAdapter
from rox.adapters.godot import GodotAdapter
from rox.adapters.families import IsaacAdapter, MuJoCoAdapter, GazeboAdapter, WebotsAdapter
from rox.ai.cloud import CloudLoxyClient
from rox.core.context import ContextBuilder
from rox.core.agent import AgentPlan, AgentRun, AgentRunStatus, AgentRuntime
from rox.core.events import ROXEvent
from rox.core.execution import ExecutionState
from rox.core.experiments import ExperimentStore
from rox.core.filesystem import ProjectFileSystem
from rox.core.git import GitWorkspace
from rox.core.loxy import LoxyDecision
from rox.core.memory import MemoryItem, MemoryStore
from rox.core.requirements import RequirementService
from rox.core.training import TrainingEngine
from rox.core.evaluation import EvaluationEngine, EvaluationCase
from rox.core.datasets import DatasetRegistry
from rox.core.deployment import DeploymentManager
from rox.core.models import ModelRegistry
from rox.core.audit import AuditLog, AuditRecord
from rox.core.permissions import PermissionLevel, PermissionManager
from rox.core.project import ProjectContext
from rox.core.state import ProjectStateStore
from rox.core.tools import Tool, ToolRegistry


class Orchestrator:
    """Shared execution brain for the overlay and enclosed workspace."""

    def __init__(self, project_root: Path):
        self.project = ProjectContext(project_root)
        self.files = ProjectFileSystem(self.project.root)
        self.project_state = ProjectStateStore(self.project.root)
        self.experiments = ExperimentStore(self.project.root)
        self.memory = MemoryStore(self.project.root)
        self.requirements = RequirementService()
        self.training = TrainingEngine(self.project.root)
        self.evaluations = EvaluationEngine()
        self.datasets = DatasetRegistry(self.project.root)
        self.models = ModelRegistry(self.project.root)
        self.deployment = DeploymentManager()
        self.audit = AuditLog(self.project.root)
        self.git = GitWorkspace(self.project.root)
        self.tools = ToolRegistry()
        self.permissions = PermissionManager()
        self.adapter: SimulatorAdapter | None = self._detect_adapter()
        self.events: list[ROXEvent] = []
        self.state = ExecutionState.IDLE

        # Production ROX keeps all AI inference in the cloud.
        # The desktop contains no local model and no provider API key.
        self.context_builder = ContextBuilder(self.project.root)
        self.cloud_loxy = CloudLoxyClient()
        self.agent_runtime = AgentRuntime(max_steps=12, timeout_seconds=300.0)
        self.pending_plan: AgentPlan | None = None

        self._register_tools()

    def _detect_adapter(self) -> SimulatorAdapter | None:
        forced = os.environ.get("ROX_SIMULATOR", "").strip().lower()
        candidates: list[tuple[str, type[SimulatorAdapter], bool]] = [
            ("godot", GodotAdapter, (self.project.root / "project.godot").is_file()),
            ("mujoco", MuJoCoAdapter, any(self.project.root.glob("*.xml"))),
            ("gazebo", GazeboAdapter, any(self.project.root.glob("*.world")) or any(self.project.root.glob("*.sdf"))),
            ("webots", WebotsAdapter, any(self.project.root.glob("*.wbt"))),
            ("isaac", IsaacAdapter, any(self.project.root.rglob("*.usd")) or any(self.project.root.rglob("*.usda"))),
        ]
        for name, adapter_type, detected in candidates:
            if forced == name or (not forced and detected):
                return adapter_type(self.project.root)
        return None

    def _register_tools(self) -> None:
        self.tools.register(
            Tool("project.inspect", "Inspect the project.", PermissionLevel.READ_ONLY,
                 lambda: self.project.inspect(),
                 input_schema={"type": "object", "properties": {}},
                 audit_event="project.inspected")
        )
        self.tools.register(
            Tool("project.read_file", "Read a project text file.", PermissionLevel.READ_ONLY,
                 self.files.read_text,
                 input_schema={"type": "object", "properties": {"relative_path": {"type": "string"}}, "required": ["relative_path"]},
                 audit_event="project.file_read")
        )
        self.tools.register(
            Tool("project.write_file", "Write a project text file.", PermissionLevel.MODIFY,
                 self.files.write_text,
                 input_schema={"type": "object", "properties": {"relative_path": {"type": "string"}, "content": {"type": "string"}}, "required": ["relative_path", "content"]},
                 audit_event="project.file_written")
        )
        if self.adapter is not None:
            self.tools.register(Tool("simulator.start", "Start the detected simulator.", PermissionLevel.EXECUTE, self.adapter.start))
            self.tools.register(Tool("simulator.stop", "Stop the detected simulator.", PermissionLevel.EXECUTE, self.adapter.stop))
            self.tools.register(Tool("simulator.observe", "Observe simulator process state.", PermissionLevel.READ_ONLY, self.adapter.observe))

        self.tools.register(
            Tool("memory.search", "Search persistent project memory.", PermissionLevel.READ_ONLY,
                 self.memory.search,
                 input_schema={"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]},
                 audit_event="memory.searched")
        )
        self.tools.register(
            Tool("memory.add", "Record a project fact or decision.", PermissionLevel.MODIFY,
                 lambda item: self.memory.add(MemoryItem(
                     kind=str(item.get("kind", "fact")),
                     content=str(item.get("content", "")),
                     source=str(item.get("source", "rox")),
                     confidence=float(item.get("confidence", 1.0)),
                 )),
                 input_schema={"type": "object", "properties": {"item": {"type": "object"}}, "required": ["item"]},
                 audit_event="memory.added")
        )
        self.tools.register(
            Tool("dataset.inspect", "Inspect a robotics dataset directory.", PermissionLevel.READ_ONLY,
                 self.datasets.inspect,
                 input_schema={"type": "object", "properties": {"root": {"type": "string"}}, "required": ["root"]},
                 audit_event="dataset.inspected")
        )
        self.tools.register(
            Tool("model.list", "List registered models.", PermissionLevel.READ_ONLY,
                 self.models.list,
                 input_schema={"type": "object", "properties": {}},
                 audit_event="model.listed")
        )
        self.tools.register(
            Tool("project.search", "Search project text without leaving the selected root.", PermissionLevel.READ_ONLY,
                 self.files.search,
                 input_schema={"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]},
                 audit_event="project.search")
        )
        self.tools.register(
            Tool("project.list_files", "List project files.", PermissionLevel.READ_ONLY,
                 self.files.list_files,
                 input_schema={"type": "object", "properties": {"limit": {"type": "integer"}}},
                 audit_event="project.files_listed")
        )
        self.tools.register(
            Tool("training.start", "Start a direct Python training process.", PermissionLevel.EXECUTE,
                 self.training.start,
                 input_schema={"type": "object", "properties": {"command": {"type": "array"}}, "required": ["command"]},
                 audit_event="training.started")
        )
        self.tools.register(
            Tool("verification.run", "Verify measured requirements deterministically.", PermissionLevel.READ_ONLY,
                 lambda requirement_set, measurements: self.requirements.verify(
                     self.requirements.parse(requirement_set), {str(k): float(v) for k, v in measurements.items()}
                 ),
                 input_schema={"type": "object", "properties": {"requirement_set": {"type": "object"}, "measurements": {"type": "object"}}, "required": ["requirement_set", "measurements"]},
                 audit_event="verification.run")
        )
        self.tools.register(
            Tool("deployment.prepare", "Prepare a versioned deployment artifact.", PermissionLevel.MODIFY,
                 lambda model, version, target, metadata=None: self.deployment.prepare(model, version, target, metadata),
                 input_schema={"type": "object", "properties": {"model": {"type": "string"}, "version": {"type": "string"}, "target": {"type": "string"}, "metadata": {"type": "object"}}, "required": ["model", "version", "target"]},
                 audit_event="deployment.prepared")
        )
        self.tools.register(
            Tool("deployment.deploy", "Deploy an already prepared artifact to a target.", PermissionLevel.HIGH_RISK,
                 lambda model, version, target, metadata=None: self.deployment.deploy(
                     self.deployment.prepare(model, version, target, metadata), authorized=True
                 ),
                 input_schema={"type": "object", "properties": {"model": {"type": "string"}, "version": {"type": "string"}, "target": {"type": "string"}, "metadata": {"type": "object"}}, "required": ["model", "version", "target"]},
                 audit_event="deployment.executed")
        )
        self.tools.register(
            Tool("experiment.compare", "Compare two persisted experiments.", PermissionLevel.READ_ONLY,
                 self.experiments.compare,
                 input_schema={"type": "object", "properties": {"left_id": {"type": "string"}, "right_id": {"type": "string"}}, "required": ["left_id", "right_id"]},
                 audit_event="experiment.compared")
        )
        self.tools.register(
            Tool("training.status", "Read a training job.", PermissionLevel.READ_ONLY,
                 self.training.status,
                 input_schema={"type": "object", "properties": {"job_id": {"type": "string"}}, "required": ["job_id"]},
                 audit_event="training.status_read")
        )
        self.tools.register(
            Tool("training.stop", "Stop a training job.", PermissionLevel.EXECUTE,
                 self.training.stop,
                 input_schema={"type": "object", "properties": {"job_id": {"type": "string"}}, "required": ["job_id"]},
                 audit_event="training.stopped")
        )
        self.tools.register(
            Tool("simulator.reset", "Reset the simulator through its adapter.", PermissionLevel.EXECUTE,
                 self.adapter.reset if self.adapter else lambda: (_ for _ in ()).throw(RuntimeError("No simulator adapter.")),
                 input_schema={"type": "object", "properties": {}},
                 audit_event="simulator.reset")
        ) if self.adapter is not None else None

        if self.adapter is not None and hasattr(self.adapter, "install_bridge"):
            self.tools.register(
                Tool("simulator.install_bridge", "Install the ROX bridge into the detected simulator project.", PermissionLevel.MODIFY,
                     self.adapter.install_bridge,
                     input_schema={"type": "object", "properties": {}},
                     audit_event="simulator.bridge_installed")
            )
        if self.adapter is not None and hasattr(self.adapter, "command"):
            self.tools.register(
                Tool("simulator.command", "Send an explicit robotics command through the simulator bridge.", PermissionLevel.EXECUTE,
                     self.adapter.command,
                     input_schema={"type": "object", "properties": {"name": {"type": "string"}, "params": {"type": "object"}}, "required": ["name"]},
                     audit_event="simulator.command")
            )
        if self.git.is_repository():
            self.tools.register(Tool("git.status", "Read Git working-tree status.", PermissionLevel.READ_ONLY, self.git.status,
                                     input_schema={"type": "object", "properties": {}}, audit_event="git.status_read"))
            self.tools.register(Tool("git.diff", "Read the current Git diff.", PermissionLevel.READ_ONLY, self.git.diff,
                                     input_schema={"type": "object", "properties": {}}, audit_event="git.diff_read"))
            self.tools.register(Tool("git.log", "Read recent Git history.", PermissionLevel.READ_ONLY, self.git.log,
                                     input_schema={"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}}}, audit_event="git.log_read"))
            self.tools.register(Tool("git.branch", "Read the current Git branch.", PermissionLevel.READ_ONLY, self.git.branch,
                                     input_schema={"type": "object", "properties": {}}, audit_event="git.branch_read"))
            self.tools.register(Tool("git.checkout", "Switch to an existing Git branch.", PermissionLevel.MODIFY, self.git.checkout,
                                     input_schema={"type": "object", "properties": {"ref": {"type": "string"}}, "required": ["ref"]}, audit_event="git.checkout"))
            self.tools.register(Tool("git.snapshot", "Capture the current Git commit for rollback.", PermissionLevel.READ_ONLY, self.git.snapshot,
                                     input_schema={"type": "object", "properties": {}}, audit_event="git.snapshot"))
            self.tools.register(Tool("git.rollback_file", "Restore one project file to the current commit.", PermissionLevel.HIGH_RISK, self.git.rollback_file,
                                     input_schema={"type": "object", "properties": {"relative_path": {"type": "string"}}, "required": ["relative_path"]}, audit_event="git.rollback_file"))
            self.tools.register(Tool("git.commit", "Create a commit from already-staged changes.", PermissionLevel.MODIFY, self.git.commit,
                                     input_schema={"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]}, audit_event="git.commit"))

    def _run_registered_tool(self, name: str, arguments: dict[str, object]) -> object:
        tool = self.tools.require(name)
        self.tools.validate_arguments(name, arguments)
        if not self.permissions.can(tool.permission):
            raise PermissionError(
                f"{name} requires {tool.permission.value}; current permission is {self.permissions.level.value}."
            )
        self.state = ExecutionState.OBSERVING if name.endswith(".observe") else ExecutionState.EXECUTING
        redacted = dict(arguments)
        if name == "project.write_file" and "content" in redacted:
            redacted["content"] = f"<{len(str(redacted['content']))} chars>"
        self.events.append(
            ROXEvent.create(
                "tool.started",
                tool=name,
                permission=tool.permission.value,
                arguments=redacted,
            )
        )
        try:
            result = tool.handler(**arguments)
        except Exception as exc:
            self.state = ExecutionState.FAILED
            self.events.append(ROXEvent.create("tool.failed", tool=name, error=str(exc)))
            raise
        self.events.append(ROXEvent.create(tool.audit_event or f"tool.{name}", tool=name))
        self.state = ExecutionState.COMPLETED
        return result

    def _execute_plan(self, plan: AgentPlan) -> AgentRun:
        self.events.append(
            ROXEvent.create("agent.started", plan_id=plan.id, goal=plan.goal, steps=len(plan.steps))
        )
        run = self.agent_runtime.execute(
            plan,
            self._run_registered_tool,
            self.permissions.can,
        )
        if run.status is AgentRunStatus.COMPLETED:
            self.state = ExecutionState.COMPLETED
            self.events.append(
                ROXEvent.create("agent.completed", plan_id=plan.id, completed_steps=run.completed_steps)
            )
        else:
            self.state = ExecutionState.FAILED
            self.events.append(
                ROXEvent.create(
                    "agent.failed",
                    plan_id=plan.id,
                    error=run.error or run.status.value,
                    completed_steps=run.completed_steps,
                )
            )
        return run

    def _run_tool(self, name: str, *args: object) -> object:
        tool = self.tools.require(name)
        if not self.permissions.can(tool.permission):
            raise PermissionError(
                f"{name} requires {tool.permission.value}; current permission is {self.permissions.level.value}."
            )
        self.state = ExecutionState.EXECUTING
        self.events.append(ROXEvent.create("tool.started", tool=name, permission=tool.permission.value))
        try:
            result = tool.handler(*args)
        except Exception as exc:
            self.state = ExecutionState.FAILED
            self.events.append(ROXEvent.create("tool.failed", tool=name, error=str(exc)))
            raise
        self.events.append(ROXEvent.create("tool.completed", tool=name))
        self.state = ExecutionState.COMPLETED
        return result

    def _execute_command(self, command: str) -> str:
        lowered = command.lower()
        if lowered == "start godot":
            self._run_tool("simulator.start")
            return "Godot started successfully."
        if lowered == "stop godot":
            self._run_tool("simulator.stop")
            return "Godot stopped successfully."
        if lowered == "git status":
            return str(self._run_tool("git.status"))
        if lowered == "git diff":
            return str(self._run_tool("git.diff"))
        if lowered == "git branch":
            return str(self._run_tool("git.branch"))
        if lowered == "git log":
            return str(self._run_tool("git.log"))
        if lowered.startswith("git log ") and command[8:].strip().isdigit():
            return str(self._run_tool("git.log", int(command[8:].strip())))
        if lowered.startswith("git checkout "):
            return str(self._run_tool("git.checkout", command[13:].strip()))
        if lowered.startswith("git commit "):
            return str(self._run_tool("git.commit", command[11:].strip()))
        if lowered.startswith("read "):
            return str(self._run_tool("project.read_file", command[5:].strip()))
        if lowered.startswith("write ") and " = " in command:
            target, content = command[6:].split(" = ", 1)
            if not target.strip():
                raise ValueError("Write requires a project-relative path.")
            return f"Wrote {self._run_tool('project.write_file', target.strip(), content)}."
        raise ValueError("No executable structured tool matches this command.")

    def _required_permission(self, command: str) -> PermissionLevel | None:
        lowered = command.lower()
        if lowered.startswith(("git status", "git diff", "git branch", "git log", "read ")):
            return PermissionLevel.READ_ONLY
        if lowered.startswith(("git checkout ", "git commit ", "write ")):
            return PermissionLevel.MODIFY
        if lowered in {"start godot", "stop godot"}:
            return PermissionLevel.EXECUTE
        return None

    def approve(self, command: str) -> str:
        if self.pending_plan is not None:
            plan = self.pending_plan
            self.pending_plan = None
            required = max(
                (step.permission for step in plan.steps),
                key=lambda level: {
                    PermissionLevel.READ_ONLY: 0,
                    PermissionLevel.MODIFY: 1,
                    PermissionLevel.EXECUTE: 2,
                    PermissionLevel.HIGH_RISK: 3,
                }[level],
            )
            previous = self.permissions.level
            self.permissions.set_level(required)
            self.events.append(
                ROXEvent.create("permission.approved", plan_id=plan.id, level=required.value)
            )
            try:
                run = self._execute_plan(plan)
                if run.status is AgentRunStatus.COMPLETED:
                    return (
                        f"ROX completed the approved plan.\n"
                        f"Goal: {plan.goal}\n"
                        f"Steps completed: {run.completed_steps}/{len(plan.steps)}"
                    )
                return f"ROX execution failed after {run.completed_steps} step(s): {run.error}"
            finally:
                self.permissions.set_level(previous)

        required = self._required_permission(command)
        if required is None:
            return "There is no pending operation to approve."
        previous = self.permissions.level
        self.permissions.set_level(required)
        self.events.append(
            ROXEvent.create("permission.approved", command=command, level=required.value)
        )
        try:
            return self._execute_command(command)
        except Exception as exc:
            self.state = ExecutionState.FAILED
            return f"Execution failed: {exc}"
        finally:
            self.permissions.set_level(previous)

    def _loxy_status(self) -> str:
        if not self.cloud_loxy.configured:
            return "Loxy is offline: cloud AI is disabled or unavailable. ROX can still use local structured tools."
        return "Loxy is online: project-aware context and model routing are configured."

    def handle(self, text: str) -> str:
        command = text.strip()
        if not command:
            return "Tell me what you want ROX to do."

        self.events.append(ROXEvent.create("user.intent", text=command))
        self.audit.append(AuditRecord("user.intent", "user", "received", {"length": len(command)}))
        lowered = command.lower()

        if lowered in {"status", "project status", "what is this project"}:
            return self.project.summary()
        if lowered in {"loxy", "loxy status", "ai status"}:
            return self._loxy_status()
        if lowered in {"inspect", "inspect project", "inspect workspace"}:
            self.state = ExecutionState.UNDERSTANDING
            if self.adapter is not None:
                status = self.adapter.connect()
                details = self.adapter.inspect()
                self.events.append(ROXEvent.create("adapter.inspected", adapter=status.name, connected=status.connected))
                self.state = ExecutionState.COMPLETED
                return f"Adapter: {status.name}\nConnected: {status.connected}\n{status.details}\nProject details: {details}"
            self.state = ExecutionState.COMPLETED
            return self.project.inspect()
        if lowered == "tools":
            return "\n".join(f"{tool.name} [{tool.permission.value}] — {tool.description}" for tool in self.tools.list())
        if lowered in {"observe", "observe simulator"}:
            try:
                return f"Simulator observation: {self._run_tool('simulator.observe')}"
            except KeyError:
                return "No simulator adapter is connected."
            except Exception as exc:
                return f"Observation failed: {exc}"

        required = self._required_permission(command)
        if required is not None:
            self.state = ExecutionState.PLANNING
            if not self.permissions.can(required):
                self.state = ExecutionState.WAITING_FOR_APPROVAL
                return f"Approval required for {required.value}.\nPlanned action: {command}"
            try:
                return self._execute_command(command)
            except Exception as exc:
                self.state = ExecutionState.FAILED
                return f"Execution failed: {exc}"

        if self.cloud_loxy.configured:
            self.state = ExecutionState.UNDERSTANDING
            try:
                snapshot = self.context_builder.build()
                triage = self.cloud_loxy.triage(command, snapshot)
                self.events.append(
                    ROXEvent.create("loxy.triaged", decision=triage.decision.value, reason=triage.reason)
                )
                if triage.decision is LoxyDecision.SIMPLE:
                    result = self.cloud_loxy.respond(command, snapshot)
                    self.state = ExecutionState.COMPLETED
                    return f"Loxy [{result.decision.value} • {result.model}]\n{result.text}"

                self.state = ExecutionState.PLANNING
                plan, response, _ = self.cloud_loxy.plan(
                    command,
                    self.tools.schemas(),
                    self.tools.permissions(),
                    snapshot,
                    max_steps=self.agent_runtime.max_steps,
                )
                self.events.append(
                    ROXEvent.create(
                        "agent.planned",
                        plan_id=plan.id,
                        model=response.model,
                        goal=plan.goal,
                        steps=len(plan.steps),
                        input_tokens=response.input_tokens,
                        output_tokens=response.output_tokens,
                    )
                )
                required = max(
                    (step.permission for step in plan.steps),
                    key=lambda level: {
                        PermissionLevel.READ_ONLY: 0,
                        PermissionLevel.MODIFY: 1,
                        PermissionLevel.EXECUTE: 2,
                        PermissionLevel.HIGH_RISK: 3,
                    }[level],
                )
                if required is PermissionLevel.READ_ONLY:
                    run = self._execute_plan(plan)
                    if run.status is AgentRunStatus.COMPLETED:
                        return (
                            f"ROX executed the read-only plan.\n"
                            f"Goal: {plan.goal}\n"
                            f"Steps completed: {run.completed_steps}/{len(plan.steps)}"
                        )
                    return f"ROX plan failed: {run.error}"

                self.pending_plan = plan
                self.state = ExecutionState.WAITING_FOR_APPROVAL
                lines = [f"Goal: {plan.goal}", f"Plan ID: {plan.id}"]
                for step in plan.steps:
                    lines.append(
                        f"{step.id}. [{step.permission.value}] {step.description} → {step.call.tool}"
                    )
                return (
                    "Approval required for this ROX agent plan.\n"
                    + "\n".join(lines)
                    + "\n\nROX will execute exactly these registered operations after approval."
                )
            except Exception as exc:
                self.state = ExecutionState.FAILED
                self.events.append(ROXEvent.create("loxy.failed", error=str(exc)))
                return f"Loxy/agent planning failed: {exc}"

        return (
            "Intent received, but no matching structured tool is registered yet. "
            "ROX cloud AI is unavailable; configure ROX_API_URL and ensure the cloud service is online."
        )
