from __future__ import annotations

import asyncio
import io
import os
import zipfile
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .models import CreateWorkflowRequest, FileWriteRequest, ResolveCheckpointRequest, RunScriptRequest, SettingWriteRequest
from .state_store import StateStore
from .workflow_defs import TEMPLATES
from .workflow_engine import WorkflowEngine, compile_latex, run_python_script
from .workspace import list_files, safe_join

app = FastAPI(title="Math Modeling Agent", version="1.0.0")
store = StateStore()
engine = WorkflowEngine(store=store)
running_tasks: dict[str, asyncio.Task] = {}


def get_workspace_or_404(workflow_id: str) -> Path:
    workflow = store.get_workflow(workflow_id)
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return Path(workflow["workspace_dir"])


async def run_and_log(workflow_id: str, coro) -> None:
    try:
        await coro
    except Exception as exc:
        store.add_log(workflow_id, None, "error", f"Background task failed: {exc}")


def schedule_workflow(workflow_id: str, coro_factory: Callable[[], Awaitable[None]]) -> dict[str, str]:
    task = running_tasks.get(workflow_id)
    if task and not task.done():
        return {"status": "already_running"}
    running_tasks[workflow_id] = asyncio.create_task(run_and_log(workflow_id, coro_factory()))
    return {"status": "accepted"}


@app.get("/api/health")
def health() -> dict[str, object]:
    return {"status": "ok", "executor_configured": bool(os.environ.get("MATH_AGENT_EXECUTOR_COMMAND") or os.environ.get("OPENAI_API_KEY"))}


@app.get("/api/templates")
def list_templates() -> list[dict]:
    return [template.model_dump() for template in TEMPLATES.values()]


@app.get("/api/workflows")
def list_workflows() -> list[dict]:
    return store.list_workflows()


@app.post("/api/workflows")
def create_workflow(request: CreateWorkflowRequest) -> dict:
    try:
        workflow = engine.create_workflow(request.template, request.title, request.params)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return workflow.model_dump(mode="json")


@app.get("/api/workflows/{workflow_id}")
def get_workflow(workflow_id: str) -> dict:
    workflow = store.get_workflow(workflow_id)
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return {
        "workflow": workflow,
        "steps": store.list_steps(workflow_id),
        "checkpoint": store.get_current_checkpoint(workflow_id),
        "evaluations": store.list_evaluations(workflow_id),
    }


@app.post("/api/workflows/{workflow_id}/start")
async def start_workflow(workflow_id: str) -> dict[str, str]:
    if not store.get_workflow(workflow_id):
        raise HTTPException(status_code=404, detail="Workflow not found")
    return schedule_workflow(workflow_id, lambda: engine.start(workflow_id))


@app.post("/api/workflows/{workflow_id}/resume")
async def resume_workflow(workflow_id: str) -> dict[str, str]:
    if not store.get_workflow(workflow_id):
        raise HTTPException(status_code=404, detail="Workflow not found")
    return schedule_workflow(workflow_id, lambda: engine.start(workflow_id))


@app.post("/api/workflows/{workflow_id}/steps/{skill_name}/rerun")
async def rerun_step(workflow_id: str, skill_name: str) -> dict[str, str]:
    if not store.get_workflow(workflow_id):
        raise HTTPException(status_code=404, detail="Workflow not found")
    return schedule_workflow(workflow_id, lambda: engine.rerun_step(workflow_id, skill_name))


@app.get("/api/workflows/{workflow_id}/logs")
def get_logs(workflow_id: str, after_id: int = 0, limit: int = 300) -> list[dict]:
    if not store.get_workflow(workflow_id):
        raise HTTPException(status_code=404, detail="Workflow not found")
    return store.list_logs(workflow_id, after_id=after_id, limit=limit)


@app.get("/api/workflows/{workflow_id}/checkpoints/current")
def get_checkpoint(workflow_id: str) -> dict | None:
    if not store.get_workflow(workflow_id):
        raise HTTPException(status_code=404, detail="Workflow not found")
    return store.get_current_checkpoint(workflow_id)


@app.post("/api/workflows/{workflow_id}/checkpoints/resolve")
async def resolve_checkpoint(workflow_id: str, request: ResolveCheckpointRequest) -> dict[str, str]:
    if not store.get_workflow(workflow_id):
        raise HTTPException(status_code=404, detail="Workflow not found")
    return schedule_workflow(
        workflow_id,
        lambda: engine.resolve_checkpoint(workflow_id, request.action, request.feedback, request.continue_workflow),
    )


@app.get("/api/workflows/{workflow_id}/artifacts")
def artifacts(workflow_id: str) -> list[dict]:
    workspace = get_workspace_or_404(workflow_id)
    return list_files(workspace)


@app.get("/api/workflows/{workflow_id}/file")
def read_file(workflow_id: str, path: str = Query(...)) -> dict[str, str]:
    workspace = get_workspace_or_404(workflow_id)
    target = safe_join(workspace, path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    try:
        return {"path": path, "content": target.read_text(encoding="utf-8", errors="replace")}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"File is not readable as text: {exc}") from exc


@app.put("/api/workflows/{workflow_id}/file")
def write_file(workflow_id: str, request: FileWriteRequest) -> dict[str, str]:
    workspace = get_workspace_or_404(workflow_id)
    target = safe_join(workspace, request.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(request.content, encoding="utf-8")
    store.add_log(workflow_id, None, "info", f"File saved: {request.path}")
    return {"status": "saved", "path": request.path}


@app.post("/api/workflows/{workflow_id}/upload")
async def upload_file(workflow_id: str, file: UploadFile = File(...)) -> dict[str, str]:
    workspace = get_workspace_or_404(workflow_id)
    target = safe_join(workspace, "user_data/" + (file.filename or "upload.bin"))
    target.parent.mkdir(parents=True, exist_ok=True)
    data = await file.read()
    target.write_bytes(data)
    rel = target.relative_to(workspace).as_posix()
    store.add_log(workflow_id, None, "info", f"Uploaded {rel}")
    return {"status": "uploaded", "path": rel}


@app.get("/api/workflows/{workflow_id}/download")
def download_file(workflow_id: str, path: str = Query(...)) -> FileResponse:
    workspace = get_workspace_or_404(workflow_id)
    target = safe_join(workspace, path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(target, filename=target.name)


@app.get("/api/workflows/{workflow_id}/export")
def export_workspace(workflow_id: str) -> StreamingResponse:
    workspace = get_workspace_or_404(workflow_id)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in workspace.rglob("*"):
            if path.is_file():
                archive.write(path, path.relative_to(workspace).as_posix())
    buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/zip", headers={"Content-Disposition": f"attachment; filename={workflow_id}.zip"})


@app.post("/api/workflows/{workflow_id}/run-script")
def run_script(workflow_id: str, request: RunScriptRequest) -> dict[str, object]:
    workspace = get_workspace_or_404(workflow_id)
    try:
        result = run_python_script(workspace, request.path, request.args, request.timeout_seconds)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store.add_log(workflow_id, request.path, "info", f"Script return code: {result['return_code']}")
    return result


@app.post("/api/workflows/{workflow_id}/compile")
def compile_paper(workflow_id: str) -> dict[str, object]:
    workspace = get_workspace_or_404(workflow_id)
    try:
        result = compile_latex(workspace)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store.add_log(workflow_id, "compile", "info", f"Compile return code: {result['return_code']}")
    return result


@app.get("/api/settings")
def get_settings() -> dict[str, str]:
    values = store.get_settings()
    values["executor_configured"] = str(bool(os.environ.get("MATH_AGENT_EXECUTOR_COMMAND") or os.environ.get("OPENAI_API_KEY"))).lower()
    values["model"] = os.environ.get("MATH_AGENT_MODEL") or os.environ.get("OPENAI_MODEL", "")
    values["provider"] = os.environ.get("MATH_AGENT_PROVIDER", "")
    return values


@app.put("/api/settings")
def set_setting(request: SettingWriteRequest) -> dict[str, str]:
    store.set_setting(request.key, request.value)
    return {"status": "saved"}


@app.websocket("/ws/{workflow_id}")
async def websocket_logs(websocket: WebSocket, workflow_id: str) -> None:
    await websocket.accept()
    last_id = 0
    try:
        while True:
            logs = store.list_logs(workflow_id, after_id=last_id, limit=100)
            for log in logs:
                last_id = max(last_id, int(log["id"]))
                await websocket.send_json({"type": "log", "data": log})
            await websocket.send_json({"type": "state", "data": store.get_workflow(workflow_id)})
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        return


frontend_dir = settings.resolved_frontend_dir()
if frontend_dir.exists():
    app.mount("/assets", StaticFiles(directory=str(frontend_dir / "assets")), name="assets") if (frontend_dir / "assets").exists() else None


@app.get("/{full_path:path}", response_class=HTMLResponse)
def spa(full_path: str) -> HTMLResponse:
    index = settings.resolved_frontend_dir() / "index.html"
    if index.exists():
        return HTMLResponse(index.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Math Modeling Agent</h1><p>Frontend is not installed.</p>")
