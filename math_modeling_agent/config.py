from __future__ import annotations

from pathlib import Path
from pydantic import BaseModel


class AgentSettings(BaseModel):
    """Runtime paths and switches for the local agent."""

    project_root: Path = Path(__file__).resolve().parents[1]
    workspace_root: Path | None = None
    skills_root: Path | None = None
    database_path: Path | None = None
    executor_command: str | None = None
    checkpoint_timeout_seconds: int = 0

    def resolved_workspace_root(self) -> Path:
        return (self.workspace_root or self.project_root / "workspaces").resolve()

    def resolved_skills_root(self) -> Path:
        return (self.skills_root or self.project_root / "skills").resolve()

    def resolved_database_path(self) -> Path:
        return (self.database_path or self.project_root / "agent_state.sqlite3").resolve()

    def resolved_frontend_dir(self) -> Path:
        return (self.project_root / "frontend").resolve()


settings = AgentSettings()
