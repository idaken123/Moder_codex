from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import settings
from .models import StepDef, StepStatus, WorkflowInfo, WorkflowStatus


SCHEMA = """
CREATE TABLE IF NOT EXISTS workflows (
  id TEXT PRIMARY KEY,
  template TEXT NOT NULL,
  title TEXT NOT NULL,
  params TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL,
  current_step TEXT,
  workspace_dir TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_steps (
  workflow_id TEXT NOT NULL,
  skill_name TEXT NOT NULL,
  display_name TEXT NOT NULL,
  step_order INTEGER NOT NULL,
  status TEXT NOT NULL,
  has_checkpoint INTEGER NOT NULL DEFAULT 0,
  checkpoint_type TEXT,
  output_files TEXT NOT NULL DEFAULT '[]',
  started_at TEXT,
  completed_at TEXT,
  error_message TEXT,
  PRIMARY KEY (workflow_id, skill_name)
);

CREATE TABLE IF NOT EXISTS workflow_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workflow_id TEXT NOT NULL,
  step_name TEXT,
  level TEXT NOT NULL,
  message TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checkpoints (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workflow_id TEXT NOT NULL,
  step_name TEXT NOT NULL,
  checkpoint_type TEXT NOT NULL,
  data TEXT NOT NULL DEFAULT '{}',
  response TEXT,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evaluations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workflow_id TEXT NOT NULL,
  step_name TEXT,
  category TEXT NOT NULL,
  score REAL,
  message TEXT NOT NULL,
  created_at TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_loads(value: str, fallback: Any) -> Any:
    try:
        return json.loads(value)
    except Exception:
        return fallback


class StateStore:
    def __init__(self, database_path: Path | None = None) -> None:
        self.database_path = (database_path or settings.resolved_database_path()).resolve()
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database_path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    def create_workflow(self, workflow: WorkflowInfo, steps: list[StepDef]) -> None:
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO workflows VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    workflow.id,
                    workflow.template,
                    workflow.title,
                    json.dumps(workflow.params, ensure_ascii=False),
                    workflow.status.value,
                    workflow.current_step,
                    str(workflow.workspace_dir),
                    now,
                    now,
                ),
            )
            for index, step in enumerate(steps, start=1):
                conn.execute(
                    "INSERT INTO workflow_steps VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        workflow.id,
                        step.skill_name,
                        step.display_name,
                        index,
                        StepStatus.PENDING.value,
                        1 if step.has_checkpoint else 0,
                        step.checkpoint_type.value if step.checkpoint_type else None,
                        json.dumps(step.output_files, ensure_ascii=False),
                        None,
                        None,
                        None,
                    ),
                )

    def list_workflows(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM workflows ORDER BY created_at DESC").fetchall()
            return [self._decode_workflow(dict(row)) for row in rows]

    def get_workflow(self, workflow_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM workflows WHERE id = ?", (workflow_id,)).fetchone()
            return self._decode_workflow(dict(row)) if row else None

    def list_steps(self, workflow_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM workflow_steps WHERE workflow_id = ? ORDER BY step_order",
                (workflow_id,),
            ).fetchall()
            items = []
            for row in rows:
                item = dict(row)
                item["output_files"] = _json_loads(item.get("output_files") or "[]", [])
                item["has_checkpoint"] = bool(item.get("has_checkpoint"))
                items.append(item)
            return items

    def update_workflow(self, workflow_id: str, status: WorkflowStatus, current_step: str | None = None) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE workflows SET status = ?, current_step = ?, updated_at = ? WHERE id = ?",
                (status.value, current_step, utc_now(), workflow_id),
            )

    def update_step(self, workflow_id: str, skill_name: str, status: StepStatus, error_message: str | None = None) -> None:
        started_at = utc_now() if status == StepStatus.RUNNING else None
        completed_at = utc_now() if status in {StepStatus.COMPLETED, StepStatus.FAILED, StepStatus.WAITING_CHECKPOINT} else None
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE workflow_steps
                SET status = ?,
                    error_message = ?,
                    started_at = COALESCE(started_at, ?),
                    completed_at = CASE WHEN ? IS NULL THEN completed_at ELSE ? END
                WHERE workflow_id = ? AND skill_name = ?
                """,
                (status.value, error_message, started_at, completed_at, completed_at, workflow_id, skill_name),
            )

    def reset_step(self, workflow_id: str, skill_name: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE workflow_steps SET status = ?, error_message = NULL, started_at = NULL, completed_at = NULL WHERE workflow_id = ? AND skill_name = ?",
                (StepStatus.PENDING.value, workflow_id, skill_name),
            )

    def mark_previous_completed(self, workflow_id: str, before_order: int) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE workflow_steps SET status = ? WHERE workflow_id = ? AND step_order < ? AND status != ?",
                (StepStatus.COMPLETED.value, workflow_id, before_order, StepStatus.COMPLETED.value),
            )

    def add_log(self, workflow_id: str, step_name: str | None, level: str, message: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO workflow_logs (workflow_id, step_name, level, message, created_at) VALUES (?, ?, ?, ?, ?)",
                (workflow_id, step_name, level, message[-12000:], utc_now()),
            )

    def list_logs(self, workflow_id: str, after_id: int = 0, limit: int = 300) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM workflow_logs WHERE workflow_id = ? AND id > ? ORDER BY id ASC LIMIT ?",
                (workflow_id, after_id, limit),
            ).fetchall()
            return [dict(row) for row in rows]

    def create_checkpoint(self, workflow_id: str, step_name: str, checkpoint_type: str, data: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE checkpoints SET status = 'superseded' WHERE workflow_id = ? AND step_name = ? AND status = 'waiting'",
                (workflow_id, step_name),
            )
            conn.execute(
                "INSERT INTO checkpoints (workflow_id, step_name, checkpoint_type, data, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (workflow_id, step_name, checkpoint_type, json.dumps(data, ensure_ascii=False), "waiting", utc_now()),
            )

    def get_current_checkpoint(self, workflow_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM checkpoints WHERE workflow_id = ? AND status = 'waiting' ORDER BY id DESC LIMIT 1",
                (workflow_id,),
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            item["data"] = _json_loads(item.get("data") or "{}", {})
            return item

    def resolve_checkpoint(self, checkpoint_id: int, status: str, response: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE checkpoints SET status = ?, response = ?, resolved_at = ? WHERE id = ?",
                (status, json.dumps(response, ensure_ascii=False), utc_now(), checkpoint_id),
            )

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (key, value, utc_now()),
            )

    def get_settings(self) -> dict[str, str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
            return {row["key"]: row["value"] for row in rows}

    def add_evaluation(self, workflow_id: str, step_name: str | None, category: str, score: float | None, message: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO evaluations (workflow_id, step_name, category, score, message, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (workflow_id, step_name, category, score, message, utc_now()),
            )

    def list_evaluations(self, workflow_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM evaluations WHERE workflow_id = ? ORDER BY id", (workflow_id,)).fetchall()
            return [dict(row) for row in rows]

    @staticmethod
    def _decode_workflow(item: dict[str, Any]) -> dict[str, Any]:
        item["params"] = _json_loads(item.get("params") or "{}", {})
        return item
