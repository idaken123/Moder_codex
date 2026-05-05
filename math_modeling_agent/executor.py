from __future__ import annotations

import asyncio
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .models import RunResult
from .problem_analysis import run_comp_problem_analysis
from .skill_registry import SkillRegistry
from .workspace import build_context_summary, safe_join


JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


class SkillExecutor:
    """Runs a skill through a command runner or an OpenAI-compatible API.

    Supported modes:
    - command: set MATH_AGENT_EXECUTOR_COMMAND, for example a Claude CLI command.
    - openai: set OPENAI_API_KEY plus OPENAI_BASE_URL and MATH_AGENT_MODEL/OPENAI_MODEL.
    - dry_run: set MATH_AGENT_PROVIDER=dry_run to create contract-valid placeholders.
    """

    def __init__(self, registry: SkillRegistry | None = None, command: str | None = None) -> None:
        self.registry = registry or SkillRegistry()
        self.command = command or os.environ.get("MATH_AGENT_EXECUTOR_COMMAND")

    async def run_skill(
        self,
        skill_name: str,
        arguments: str,
        cwd: Path,
        expected_outputs: list[str] | None = None,
        main_output_file: str | None = None,
    ) -> RunResult:
        prompt = self.registry.load(skill_name)
        if not prompt:
            return RunResult(return_code=2, stderr=f"Skill {skill_name} is empty.", message="missing_skill_content")

        if skill_name == "comp-prob-analysis":
            return await asyncio.to_thread(run_comp_problem_analysis, arguments, cwd)

        provider = os.environ.get("MATH_AGENT_PROVIDER", "").lower().strip()
        if provider == "dry_run":
            return self._dry_run(skill_name, arguments, cwd, expected_outputs or [], main_output_file)
        if self.command:
            return await self._run_command(prompt, skill_name, arguments, cwd, expected_outputs or [], main_output_file)
        if os.environ.get("OPENAI_API_KEY"):
            return await asyncio.to_thread(self._run_openai, prompt, skill_name, arguments, cwd, expected_outputs or [], main_output_file)
        return RunResult(
            return_code=3,
            stderr=(
                "No executor configured. Set MATH_AGENT_EXECUTOR_COMMAND for a local agent runner, "
                "or set OPENAI_API_KEY/OPENAI_BASE_URL/MATH_AGENT_MODEL for OpenAI-compatible execution, "
                "or set MATH_AGENT_PROVIDER=dry_run for a non-LLM smoke test."
            ),
            message="missing_executor",
        )

    async def _run_command(
        self,
        prompt: str,
        skill_name: str,
        arguments: str,
        cwd: Path,
        expected_outputs: list[str],
        main_output_file: str | None,
    ) -> RunResult:
        payload = self._build_full_prompt(prompt, skill_name, arguments, cwd, expected_outputs, main_output_file, command_mode=True)
        proc = await asyncio.create_subprocess_shell(
            self.command or "",
            cwd=str(cwd),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate(payload.encode("utf-8"))
        return RunResult(
            return_code=proc.returncode or 0,
            stdout=stdout.decode("utf-8", errors="replace"),
            stderr=stderr.decode("utf-8", errors="replace"),
        )

    def _run_openai(
        self,
        prompt: str,
        skill_name: str,
        arguments: str,
        cwd: Path,
        expected_outputs: list[str],
        main_output_file: str | None,
    ) -> RunResult:
        base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        model = os.environ.get("MATH_AGENT_MODEL") or os.environ.get("OPENAI_MODEL")
        if not model:
            return RunResult(return_code=3, stderr="Set MATH_AGENT_MODEL or OPENAI_MODEL.", message="missing_model")

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are a rigorous mathematical modeling workflow agent. Return only valid JSON when asked."},
                {"role": "user", "content": self._build_full_prompt(prompt, skill_name, arguments, cwd, expected_outputs, main_output_file, command_mode=False)},
            ],
            "temperature": float(os.environ.get("MATH_AGENT_TEMPERATURE", "0.2")),
        }
        request = urllib.request.Request(
            base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=int(os.environ.get("MATH_AGENT_HTTP_TIMEOUT", "240"))) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            return RunResult(return_code=4, stderr=f"LLM HTTP error {exc.code}: {detail}", message="llm_http_error")
        except Exception as exc:
            return RunResult(return_code=4, stderr=f"LLM request failed: {exc}", message="llm_request_failed")

        content = body.get("choices", [{}])[0].get("message", {}).get("content", "")
        return self._apply_json_response(content, cwd, main_output_file)

    def _build_full_prompt(
        self,
        prompt: str,
        skill_name: str,
        arguments: str,
        cwd: Path,
        expected_outputs: list[str],
        main_output_file: str | None,
        command_mode: bool,
    ) -> str:
        context = build_context_summary(cwd)
        output_contract = ""
        if command_mode:
            output_contract = (
                "\nYou may edit files directly under the current workspace. "
                "Do not write outside the workspace."
            )
        else:
            output_contract = (
                "\nReturn ONLY valid JSON with this shape:\n"
                "{\"summary\": \"short status\", \"files\": [{\"path\": \"relative/path\", \"content\": \"full file content\"}], "
                "\"evaluations\": [{\"category\": \"quality\", \"score\": 0.0, \"message\": \"note\"}]}\n"
                "Every expected output file must be included in files unless it is a binary PDF generated by a compiler."
            )
        return (
            f"# Skill: {skill_name}\n\n"
            f"# Task Argument\n{arguments}\n\n"
            f"# Skill Instructions\n{prompt.replace('$ARGUMENTS', arguments)}\n\n"
            f"# Expected Outputs\n{expected_outputs}\nMain output: {main_output_file}\n"
            f"{output_contract}\n\n"
            f"# Current Workspace\n{context}\n"
        )

    def _apply_json_response(self, content: str, cwd: Path, main_output_file: str | None) -> RunResult:
        match = JSON_RE.search(content.strip())
        if not match:
            if main_output_file:
                target = safe_join(cwd, main_output_file)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                return RunResult(return_code=0, stdout="LLM response written to main output.", files_written=[main_output_file])
            return RunResult(return_code=5, stderr="LLM response was not JSON and no main output file is available.", stdout=content, message="invalid_llm_response")
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            return RunResult(return_code=5, stderr=f"Could not parse LLM JSON response: {exc}\n{content[:2000]}", message="invalid_json")

        files_written: list[str] = []
        for item in data.get("files", []):
            rel = str(item.get("path", "")).strip().replace("\\", "/")
            if not rel:
                continue
            target = safe_join(cwd, rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(item.get("content", "")), encoding="utf-8")
            files_written.append(rel)
        summary = str(data.get("summary", "LLM step completed."))
        return RunResult(return_code=0, stdout=summary, files_written=files_written)

    def _dry_run(self, skill_name: str, arguments: str, cwd: Path, expected_outputs: list[str], main_output_file: str | None) -> RunResult:
        written = []
        for rel in expected_outputs:
            if rel.endswith(".pdf"):
                continue
            target = safe_join(cwd, rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                f"# Dry Run: {skill_name}\n\nTask: {arguments}\n\nThis placeholder was generated because MATH_AGENT_PROVIDER=dry_run. Configure a real LLM executor for production output.\n",
                encoding="utf-8",
            )
            written.append(rel)
        if not written and main_output_file:
            target = safe_join(cwd, main_output_file)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"# Dry Run: {skill_name}\n", encoding="utf-8")
            written.append(main_output_file)
        return RunResult(return_code=0, stdout=f"Dry-run completed for {skill_name}.", files_written=written)
