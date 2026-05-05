from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

from .executor import SkillExecutor
from .models import CheckpointAction, StepStatus, WorkflowInfo, WorkflowStatus
from .state_store import StateStore
from .workflow_defs import get_template
from .workspace import create_workspace, safe_join


class WorkflowEngine:
    def __init__(self, store: StateStore | None = None, executor: SkillExecutor | None = None) -> None:
        self.store = store or StateStore()
        self.executor = executor or SkillExecutor()
        self._locks: dict[str, asyncio.Lock] = {}

    def create_workflow(self, template_id: str, title: str, params: dict) -> WorkflowInfo:
        template = get_template(template_id)
        workflow = create_workspace(template_id, title, params)
        self.store.create_workflow(workflow, template.steps)
        self.store.add_log(workflow.id, None, "info", "Workflow created")
        return workflow

    async def start(self, workflow_id: str) -> None:
        lock = self._locks.setdefault(workflow_id, asyncio.Lock())
        async with lock:
            await self._run_until_blocked(workflow_id)

    async def _run_until_blocked(self, workflow_id: str) -> None:
        row = self.store.get_workflow(workflow_id)
        if not row:
            raise ValueError(f"Workflow not found: {workflow_id}")
        template = get_template(row["template"])
        workspace = Path(row["workspace_dir"])
        self.store.update_workflow(workflow_id, WorkflowStatus.RUNNING, row.get("current_step"))

        for step in template.steps:
            step_rows = {item["skill_name"]: item for item in self.store.list_steps(workflow_id)}
            current = step_rows.get(step.skill_name, {})
            status = current.get("status")
            if status == StepStatus.COMPLETED.value:
                continue
            if status == StepStatus.WAITING_CHECKPOINT.value:
                self.store.update_workflow(workflow_id, WorkflowStatus.PAUSED, step.skill_name)
                return

            self.store.update_workflow(workflow_id, WorkflowStatus.RUNNING, step.skill_name)
            self.store.update_step(workflow_id, step.skill_name, StepStatus.RUNNING)
            self.store.add_log(workflow_id, step.skill_name, "info", f"Starting {step.display_name}")

            result = await self.executor.run_skill(
                step.skill_name,
                row["title"],
                workspace,
                expected_outputs=step.output_files,
                main_output_file=step.main_output_file,
            )
            if result.stdout:
                self.store.add_log(workflow_id, step.skill_name, "info", result.stdout)
            if result.stderr:
                self.store.add_log(workflow_id, step.skill_name, "error", result.stderr)
            if result.files_written:
                self.store.add_log(workflow_id, step.skill_name, "info", "Files written: " + ", ".join(result.files_written))

            if result.return_code != 0:
                self.store.update_step(workflow_id, step.skill_name, StepStatus.FAILED, result.stderr or result.message)
                self.store.update_workflow(workflow_id, WorkflowStatus.FAILED, step.skill_name)
                return

            self._run_post_step_checks(workflow_id, step.skill_name, workspace, step.output_files)

            if step.has_checkpoint:
                checkpoint_data = self._checkpoint_data(workspace, step.main_output_file, step.output_files)
                self.store.create_checkpoint(
                    workflow_id,
                    step.skill_name,
                    step.checkpoint_type.value if step.checkpoint_type else "approve",
                    checkpoint_data,
                )
                self.store.update_step(workflow_id, step.skill_name, StepStatus.WAITING_CHECKPOINT)
                self.store.update_workflow(workflow_id, WorkflowStatus.PAUSED, step.skill_name)
                self.store.add_log(workflow_id, step.skill_name, "info", "Waiting for checkpoint approval or feedback")
                return

            self.store.update_step(workflow_id, step.skill_name, StepStatus.COMPLETED)

        self.store.update_workflow(workflow_id, WorkflowStatus.COMPLETED, None)
        self.store.add_log(workflow_id, None, "info", "Workflow completed")

    async def resolve_checkpoint(self, workflow_id: str, action: CheckpointAction, feedback: str = "", continue_workflow: bool = True) -> None:
        checkpoint = self.store.get_current_checkpoint(workflow_id)
        if not checkpoint:
            raise ValueError("No waiting checkpoint")
        step_name = checkpoint["step_name"]
        row = self.store.get_workflow(workflow_id)
        if not row:
            raise ValueError(f"Workflow not found: {workflow_id}")
        workspace = Path(row["workspace_dir"])

        if action == CheckpointAction.STOP:
            self.store.resolve_checkpoint(checkpoint["id"], "stopped", {"action": action.value, "feedback": feedback})
            self.store.update_workflow(workflow_id, WorkflowStatus.PAUSED, step_name)
            self.store.add_log(workflow_id, step_name, "warning", "Workflow stopped at checkpoint")
            return

        if action == CheckpointAction.FEEDBACK:
            feedback_path = safe_join(workspace, f"CHECKPOINT_FEEDBACK_{step_name}.md")
            feedback_path.write_text(feedback.strip() + "\n", encoding="utf-8")
            self.store.resolve_checkpoint(checkpoint["id"], "feedback", {"action": action.value, "feedback": feedback})
            self.store.reset_step(workflow_id, step_name)
            self.store.update_workflow(workflow_id, WorkflowStatus.PAUSED, step_name)
            self.store.add_log(workflow_id, step_name, "info", "Feedback saved; step reset for rerun")
        else:
            self.store.resolve_checkpoint(checkpoint["id"], "approved", {"action": action.value})
            self.store.update_step(workflow_id, step_name, StepStatus.COMPLETED)
            self.store.update_workflow(workflow_id, WorkflowStatus.PAUSED, step_name)
            self.store.add_log(workflow_id, step_name, "info", "Checkpoint approved")

        if continue_workflow:
            await self.start(workflow_id)

    async def rerun_step(self, workflow_id: str, skill_name: str) -> None:
        steps = self.store.list_steps(workflow_id)
        target = next((step for step in steps if step["skill_name"] == skill_name), None)
        if not target:
            raise ValueError(f"Step not found: {skill_name}")
        self.store.reset_step(workflow_id, skill_name)
        self.store.mark_previous_completed(workflow_id, int(target["step_order"]))
        self.store.update_workflow(workflow_id, WorkflowStatus.PAUSED, skill_name)
        await self.start(workflow_id)

    def _checkpoint_data(self, workspace: Path, main_output_file: str | None, output_files: list[str]) -> dict:
        data: dict[str, object] = {"main_output_file": main_output_file, "output_files": output_files, "content": ""}
        if main_output_file:
            target = safe_join(workspace, main_output_file)
            if target.exists() and target.is_file():
                try:
                    data["content"] = target.read_text(encoding="utf-8", errors="replace")[:50000]
                except Exception:
                    data["content"] = "<binary or unreadable>"
        return data

    def _run_post_step_checks(self, workflow_id: str, step_name: str, workspace: Path, output_files: list[str]) -> None:
        missing = []
        for rel in output_files:
            if rel.endswith(".pdf"):
                continue
            if not safe_join(workspace, rel).exists():
                missing.append(rel)
        if missing:
            msg = "Missing expected outputs: " + ", ".join(missing)
            self.store.add_log(workflow_id, step_name, "warning", msg)
            self.store.add_evaluation(workflow_id, step_name, "artifact_contract", 0.0, msg)
        else:
            self.store.add_evaluation(workflow_id, step_name, "artifact_contract", 1.0, "Expected text artifacts exist")


def run_python_script(workspace: Path, script_path: str, args: list[str], timeout_seconds: int) -> dict[str, object]:
    target = safe_join(workspace, script_path)
    if not target.exists():
        raise FileNotFoundError(script_path)
    proc = subprocess.run(
        ["python", str(target), *args],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
    )
    return {"return_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def compile_latex(workspace: Path, tex_path: str = "paper/main.tex", timeout_seconds: int = 120) -> dict[str, object]:
    target = safe_join(workspace, tex_path)
    if not target.exists():
        raise FileNotFoundError(tex_path)
    compiler = shutil.which("xelatex") or shutil.which("pdflatex")
    if not compiler:
        report = safe_join(workspace, "paper/COMPILE_REPORT.md")
        report.write_text("# Compile Report\n\nNo xelatex or pdflatex executable found in PATH.\n", encoding="utf-8")
        return {"return_code": 127, "stdout": "", "stderr": "No LaTeX compiler found", "compiler": None}
    proc = subprocess.run(
        [compiler, "-interaction=nonstopmode", "-halt-on-error", target.name],
        cwd=str(target.parent),
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
    )
    report = safe_join(workspace, "paper/COMPILE_REPORT.md")
    report.write_text(
        f"# Compile Report\n\nCompiler: `{compiler}`\n\nReturn code: {proc.returncode}\n\n## stdout\n```text\n{proc.stdout[-8000:]}\n```\n\n## stderr\n```text\n{proc.stderr[-8000:]}\n```\n",
        encoding="utf-8",
    )
    return {"return_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr, "compiler": compiler}
