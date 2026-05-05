from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any
from pydantic import BaseModel, Field


class WorkflowStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_CHECKPOINT = "waiting_checkpoint"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class CheckpointType(str, Enum):
    APPROVE = "approve"
    FEEDBACK = "feedback"


class CheckpointAction(str, Enum):
    APPROVE = "approve"
    FEEDBACK = "feedback"
    STOP = "stop"


class StepDef(BaseModel):
    skill_name: str
    display_name: str
    output_files: list[str] = Field(default_factory=list)
    main_output_file: str | None = None
    has_checkpoint: bool = False
    checkpoint_type: CheckpointType | None = None


class TemplateDef(BaseModel):
    template_id: str
    display_name: str
    pipeline_skill: str | None = None
    steps: list[StepDef]


class CreateWorkflowRequest(BaseModel):
    template: str
    title: str
    params: dict[str, Any] = Field(default_factory=dict)


class WorkflowInfo(BaseModel):
    id: str
    template: str
    title: str
    params: dict[str, Any] = Field(default_factory=dict)
    status: WorkflowStatus = WorkflowStatus.PENDING
    current_step: str | None = None
    workspace_dir: Path


class StepInfo(BaseModel):
    workflow_id: str
    skill_name: str
    display_name: str
    step_order: int
    status: StepStatus = StepStatus.PENDING
    has_checkpoint: bool = False
    checkpoint_type: CheckpointType | None = None
    output_files: list[str] = Field(default_factory=list)
    error_message: str | None = None


class RunResult(BaseModel):
    return_code: int
    stdout: str = ""
    stderr: str = ""
    message: str = ""
    files_written: list[str] = Field(default_factory=list)


class ResolveCheckpointRequest(BaseModel):
    action: CheckpointAction
    feedback: str = ""
    continue_workflow: bool = True


class FileWriteRequest(BaseModel):
    path: str
    content: str


class RunScriptRequest(BaseModel):
    path: str = "code/main.py"
    args: list[str] = Field(default_factory=list)
    timeout_seconds: int = 120


class SettingWriteRequest(BaseModel):
    key: str
    value: str
