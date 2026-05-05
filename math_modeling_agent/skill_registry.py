from __future__ import annotations

from pathlib import Path

from .config import settings


class SkillRegistry:
    """Loads local skill prompts without inventing missing skill content."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or settings.resolved_skills_root()).resolve()

    def skill_path(self, skill_name: str) -> Path:
        return self.root / skill_name / "SKILL.md"

    def load(self, skill_name: str) -> str:
        path = self.skill_path(skill_name)
        if not path.exists():
            raise FileNotFoundError(f"Missing skill file: {path}")
        return path.read_text(encoding="utf-8").strip()

    def is_ready(self, skill_name: str) -> bool:
        try:
            return bool(self.load(skill_name))
        except FileNotFoundError:
            return False
