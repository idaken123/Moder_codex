# 数学建模 Agent

这是一个完整的本地工作流型数学建模 Agent MVP，依据 `D:\Modex-MH-Agent\数学建模Agent架构提炼.md` 中的设计落地：模板化流水线、Skill 专家分工、本地工作区、SQLite 状态库、人工检查点、文件编辑、代码运行、LaTeX 编译和 Web 实时日志。

## 功能

- 工作流模板：国赛、华为杯、MathorCup、美赛、亚太、统计建模、泰迪杯。
- 多阶段 Agent：赛题分析、建模求解、编程实现、图表生成、论文写作、编译合规检查。
- 人工检查点：分析、建模、代码、论文阶段支持批准、反馈重跑、暂停。
- 工作区管理：上传材料、查看/编辑文件、导出 ZIP。
- 执行器：支持 OpenAI 兼容 Chat Completions、外部命令执行器、dry-run 烟测模式。
- 验证工具：运行 `code/main.py`、编译 `paper/main.tex`、记录 `evaluations`。
- Web 前端：无需 Node/Vite 构建，FastAPI 直接托管 `frontend/index.html`。

## 目录

```text
D:\Moder_codex
├─ math_modeling_agent/       # FastAPI 后端、状态机、执行器、文件 API
├─ frontend/index.html        # 无构建 Web UI
├─ skills/*/SKILL.md          # 各阶段 Agent Prompt
├─ templates/                 # 论文模板预留目录
├─ workspaces/                # 每个 workflow 的本地工作区
├─ requirements.txt
├─ pyproject.toml
└─ .env.example
```

## 安装与启动

```powershell
cd D:\Moder_codex
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn math_modeling_agent.main:app --host 127.0.0.1 --port 18088
```

打开浏览器访问：

```text
http://127.0.0.1:18088
```

## 配置执行器

### 方案 A：OpenAI 兼容 API

在启动服务前设置：

```powershell
$env:OPENAI_API_KEY="你的 key"
$env:OPENAI_BASE_URL="https://api.openai.com/v1"
$env:MATH_AGENT_MODEL="你的模型名"
$env:MATH_AGENT_TEMPERATURE="0.2"
uvicorn math_modeling_agent.main:app --host 127.0.0.1 --port 18088
```

OpenAI 兼容模式下，模型会返回 JSON 文件写入计划，后端负责把文件写入工作区，避免模型直接越权写路径。

### 方案 B：外部命令执行器

如果你有本地 CLI Agent，可设置：

```powershell
$env:MATH_AGENT_EXECUTOR_COMMAND="claude -p"
uvicorn math_modeling_agent.main:app --host 127.0.0.1 --port 18088
```

命令模式会把完整 Skill Prompt、任务参数和工作区上下文通过 stdin 传给外部命令。外部命令需要自行在当前工作区内创建文件。

### 方案 C：dry-run 烟测

不接 LLM，只验证流程、checkpoint、文件 API：

```powershell
$env:MATH_AGENT_PROVIDER="dry_run"
uvicorn math_modeling_agent.main:app --host 127.0.0.1 --port 18088
```

## API 摘要

- `GET /api/health`
- `GET /api/templates`
- `GET /api/workflows`
- `POST /api/workflows`
- `GET /api/workflows/{workflow_id}`
- `POST /api/workflows/{workflow_id}/start`
- `POST /api/workflows/{workflow_id}/resume`
- `POST /api/workflows/{workflow_id}/steps/{skill_name}/rerun`
- `GET /api/workflows/{workflow_id}/logs`
- `GET /api/workflows/{workflow_id}/checkpoints/current`
- `POST /api/workflows/{workflow_id}/checkpoints/resolve`
- `GET /api/workflows/{workflow_id}/artifacts`
- `GET /api/workflows/{workflow_id}/file?path=...`
- `PUT /api/workflows/{workflow_id}/file`
- `POST /api/workflows/{workflow_id}/upload`
- `GET /api/workflows/{workflow_id}/export`
- `POST /api/workflows/{workflow_id}/run-script`
- `POST /api/workflows/{workflow_id}/compile`
- `WS /ws/{workflow_id}`

## 标准工作区

```text
workspace-{id}
├─ CLAUDE.md
├─ user_data/
├─ PROBLEM_ANALYSIS.md
├─ MODELING_REPORT.md
├─ RESULTS.md
├─ CHECKPOINT_FEEDBACK_*.md
├─ code/
│  ├─ main.py
│  └─ outputs/
├─ figures/
│  └─ latex_includes.tex
├─ evaluations/
└─ paper/
   ├─ main.tex
   ├─ references.bib
   ├─ COMPILE_REPORT.md
   └─ main.pdf
```

## 使用流程

1. 创建 workflow，选择赛事模板。
2. 上传赛题、数据、图片和参考资料到 `user_data/`。
3. 点击“启动/继续”。
4. 在检查点阅读主产物，选择“批准并继续”或“提交反馈并重跑”。
5. 代码阶段后可点击“运行代码”。
6. 论文阶段后可点击“编译论文”。
7. 完成后导出 ZIP。

## 当前边界

- 没有内嵌 Electron、Python、Node、Git、TeX 运行时；当前使用系统环境。
- 没有实现商业授权、Skill 加密或远程续期。
- 没有实现 PDF/Word 正文抽取和图片 Vision 描述；上传文件会作为工作区文件列入上下文，文本类文件会被摘要读取。
- OpenAI 兼容模式不具备工具调用，只通过 JSON 写文件；复杂数据分析建议让生成的 `code/main.py` 在本地运行后再反馈给后续步骤。
- LaTeX 编译依赖系统 PATH 中存在 `xelatex` 或 `pdflatex`。

## 修补方向

1. 增加文档解析：PDF、Word、Excel 自动抽取为 `user_data/EXTRACTED_TEXT.md`。
2. 增加 Vision：为图片和赛题截图生成描述缓存。
3. 增加前端 Markdown/LaTeX/PDF 预览。
4. 增加 Editor Agent 沙盒 diff 应用机制。
5. 增加 Electron 打包和运行时 PATH 注入。
6. 增加更严格的自动评分器和迭代修复回路。
