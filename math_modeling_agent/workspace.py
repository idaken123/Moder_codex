from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from uuid import uuid4

from .config import settings
from .models import WorkflowInfo
from .workflow_defs import get_template


WORKSPACE_DIRS = ["user_data", "code", "code/outputs", "figures", "paper", "evaluations"]
TEXT_SUFFIXES = {".md", ".txt", ".tex", ".bib", ".csv", ".json", ".py", ".yaml", ".yml", ".log"}


def create_workspace(template_id: str, title: str, params: dict) -> WorkflowInfo:
    template = get_template(template_id)
    workflow_id = uuid4().hex
    workspace = settings.resolved_workspace_root() / f"workspace-{workflow_id}"
    workspace.mkdir(parents=True, exist_ok=False)
    for item in WORKSPACE_DIRS:
        (workspace / item).mkdir(parents=True, exist_ok=True)

    workflow = WorkflowInfo(id=workflow_id, template=template_id, title=title, params=params, workspace_dir=workspace)
    write_claude_context(workflow)
    return workflow


def write_claude_context(workflow: WorkflowInfo) -> None:
    template = get_template(workflow.template)
    lines = [
        f"# {workflow.title}",
        "",
        "## Workflow",
        f"- id: {workflow.id}",
        f"- template: {workflow.template}",
        f"- display_name: {template.display_name}",
        "",
        "## Required Workspace Contract",
        "- user_data/: uploaded problem statements, datasets, images, and references.",
        "- PROBLEM_ANALYSIS.md: problem decomposition and requirements.",
        "- MODELING_REPORT.md: assumptions, symbols, models, algorithms, validation plan.",
        "- RESULTS.md: reproducible result explanations.",
        "- code/: executable analysis code; code/outputs/ for generated data.",
        "- figures/: generated figures and latex_includes.tex.",
        "- paper/: LaTeX source, bibliography, and compiled outputs.",
        "",
        "## Steps",
    ]
    for index, step in enumerate(template.steps, start=1):
        checkpoint = step.checkpoint_type.value if step.checkpoint_type else "none"
        outputs = ", ".join(step.output_files) if step.output_files else "none"
        lines.append(f"{index}. {step.skill_name} / {step.display_name} / checkpoint={checkpoint} / outputs={outputs}")
    lines.extend(["", "## User Params", repr(workflow.params), ""])
    (workflow.workspace_dir / "CLAUDE.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def safe_join(root: Path, relative_path: str) -> Path:
    root = root.resolve()
    target = (root / relative_path).resolve()
    if root != target and root not in target.parents:
        raise ValueError("Path escapes workspace")
    return target


def scan_workspace(workspace: Path) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    for path in workspace.rglob("*"):
        if path.is_file():
            rel = path.relative_to(workspace).as_posix()
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            files.append({"path": rel, "sha256": digest, "size": str(path.stat().st_size)})
    return sorted(files, key=lambda item: item["path"])


def build_context_summary(workspace: Path, max_file_chars: int = 5000, max_total_chars: int = 30000) -> str:
    parts = ["# Workspace Snapshot"]
    total = 0
    for item in scan_workspace(workspace):
        rel = item["path"]
        path = safe_join(workspace, rel)
        parts.append(f"\n## {rel}\n- size: {item['size']} bytes\n- sha256: {item['sha256']}")
        if path.suffix.lower() in TEXT_SUFFIXES and total < max_total_chars:
            try:
                content = path.read_text(encoding="utf-8", errors="replace")[:max_file_chars]
            except Exception:
                content = ""
            total += len(content)
            parts.append("```text\n" + content + "\n```")
    return "\n".join(parts)[:max_total_chars]


def list_files(workspace: Path) -> list[dict[str, object]]:
    items = []
    for path in workspace.rglob("*"):
        if path.is_file():
            rel = path.relative_to(workspace).as_posix()
            items.append({"path": rel, "size": path.stat().st_size, "suffix": path.suffix.lower()})
    return sorted(items, key=lambda item: str(item["path"]))


def copy_upload_to_user_data(workspace: Path, source: Path, filename: str | None = None) -> str:
    target_name = filename or source.name
    target = safe_join(workspace / "user_data", target_name)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return target.relative_to(workspace).as_posix()
