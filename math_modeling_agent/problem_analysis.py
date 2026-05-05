from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

from .models import RunResult
from .workspace import safe_join


TEXT_SUFFIXES = {".md", ".txt", ".csv", ".tsv", ".json", ".tex"}
EXCEL_SUFFIXES = {".xlsx", ".xlsm"}
PDF_SUFFIXES = {".pdf"}


def run_comp_problem_analysis(title: str, workspace: Path) -> RunResult:
    """Create the first workflow artifact from uploaded competition materials."""

    user_data = workspace / "user_data"
    materials = _collect_materials(user_data)
    combined_text = "\n\n".join(item.get("text", "") for item in materials if item.get("text"))
    tasks = _extract_tasks(combined_text)
    keywords = _extract_keywords(combined_text)
    problem_type = _infer_problem_type(combined_text, title)

    extracted_path = safe_join(workspace, "user_data/EXTRACTED_TEXT.md")
    extracted_path.write_text(_render_extracted_text(title, materials), encoding="utf-8")

    output_path = safe_join(workspace, "PROBLEM_ANALYSIS.md")
    output_path.write_text(
        _render_problem_analysis(title, materials, tasks, keywords, problem_type),
        encoding="utf-8",
    )

    return RunResult(
        return_code=0,
        stdout="Built-in competition problem analysis completed.",
        files_written=["PROBLEM_ANALYSIS.md", "user_data/EXTRACTED_TEXT.md"],
    )


def _collect_materials(user_data: Path) -> list[dict[str, Any]]:
    if not user_data.exists():
        return []

    materials: list[dict[str, Any]] = []
    for path in sorted(item for item in user_data.rglob("*") if item.is_file()):
        if path.name == "EXTRACTED_TEXT.md":
            continue
        rel = path.relative_to(user_data).as_posix()
        suffix = path.suffix.lower()
        item: dict[str, Any] = {
            "path": rel,
            "suffix": suffix or "(none)",
            "size": path.stat().st_size,
            "kind": _kind_for_suffix(suffix),
            "notes": [],
            "text": "",
            "tables": [],
        }
        try:
            if suffix in PDF_SUFFIXES:
                _summarize_pdf(path, item)
            elif suffix in EXCEL_SUFFIXES:
                _summarize_excel(path, item)
            elif suffix in TEXT_SUFFIXES:
                _summarize_text(path, item)
            else:
                item["notes"].append("暂未解析该文件类型，只纳入材料清单。")
        except Exception as exc:
            item["notes"].append(f"解析失败：{exc}")
        materials.append(item)
    return materials


def _summarize_pdf(path: Path, item: dict[str, Any]) -> None:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    item["page_count"] = len(reader.pages)
    texts = []
    for index, page in enumerate(reader.pages[:20], start=1):
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            item["notes"].append(f"第 {index} 页文本抽取失败：{exc}")
            text = ""
        if text.strip():
            texts.append(f"[第 {index} 页]\n{_clean_text(text)}")
    item["text"] = "\n\n".join(texts)[:30000]
    if not item["text"]:
        item["notes"].append("未抽取到可用文本，可能是扫描版 PDF，需要 OCR。")


def _summarize_excel(path: Path, item: dict[str, Any]) -> None:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    item["sheet_count"] = len(workbook.sheetnames)
    table_lines = []
    for sheet_name in workbook.sheetnames[:12]:
        sheet = workbook[sheet_name]
        rows = []
        for row in sheet.iter_rows(min_row=1, max_row=8, values_only=True):
            rows.append([_cell_to_text(cell) for cell in row])
        non_empty_rows = [row for row in rows if any(cell for cell in row)]
        headers = _guess_headers(non_empty_rows)
        summary = {
            "sheet": sheet_name,
            "max_row": sheet.max_row,
            "max_column": sheet.max_column,
            "headers": headers,
            "preview": non_empty_rows[:5],
        }
        item["tables"].append(summary)
        table_lines.append(
            f"工作表 {sheet_name}: {sheet.max_row} 行 x {sheet.max_column} 列；字段初判："
            + ("、".join(headers[:20]) if headers else "未识别")
        )
    item["text"] = "\n".join(table_lines)
    workbook.close()


def _summarize_text(path: Path, item: dict[str, Any]) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() in {".csv", ".tsv"}:
        delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
        sample = text[:5000].splitlines()
        try:
            reader = csv.reader(sample, delimiter=delimiter)
            rows = [row for _, row in zip(range(6), reader)]
            item["tables"].append({"sheet": path.name, "preview": rows, "headers": rows[0] if rows else []})
        except Exception:
            pass
    item["text"] = _clean_text(text)[:20000]


def _render_problem_analysis(
    title: str,
    materials: list[dict[str, Any]],
    tasks: list[str],
    keywords: list[str],
    problem_type: str,
) -> str:
    material_lines = []
    data_lines = []
    for item in materials:
        notes = "；".join(item["notes"]) if item["notes"] else "已解析"
        extra = ""
        if "page_count" in item:
            extra = f"，{item['page_count']} 页"
        if "sheet_count" in item:
            extra = f"，{item['sheet_count']} 个工作表"
        material_lines.append(f"- `{item['path']}`：{item['kind']}，{_human_size(item['size'])}{extra}，{notes}")
        for table in item.get("tables", []):
            headers = table.get("headers") or []
            data_lines.append(
                f"- `{item['path']}` / `{table.get('sheet', '')}`："
                f"{table.get('max_row', '?')} 行 x {table.get('max_column', '?')} 列；"
                f"字段：{', '.join(headers[:16]) if headers else '需人工确认'}"
            )

    if not materials:
        material_lines.append("- 暂未上传赛题、附件或数据。请先把题面 PDF/Word、附件表格、说明文件上传到 `user_data/`。")
    if not data_lines:
        data_lines.append("- 暂未识别到结构化数据表；如果附件为图片或扫描版 PDF，需要补充 OCR 或手工字段说明。")

    task_lines = [f"{idx}. {task}" for idx, task in enumerate(tasks, start=1)]
    if not task_lines:
        task_lines = [
            "1. 读取题面后明确每一问的输入、输出和评分关注点。",
            "2. 建立从数据清洗、变量构造、模型求解到结果解释的完整链路。",
            "3. 对关键假设、灵敏度和误差来源做可复核说明。",
        ]

    return "\n".join(
        [
            f"# 赛题分析：{title}",
            "",
            "## 1. 结论摘要",
            f"- 初步题型判断：{problem_type}。",
            f"- 关键线索：{', '.join(keywords[:12]) if keywords else '尚未从材料中提取到稳定关键词'}。",
            "- 当前产物用于人工检查点：确认任务拆解、数据理解和下一步建模方向是否正确。",
            "",
            "## 2. 材料清单",
            *material_lines,
            "",
            "## 3. 赛题任务拆解",
            *task_lines,
            "",
            "## 4. 数据清单与字段初判",
            *data_lines,
            "",
            "## 5. 建模目标与评价指标",
            "- 明确每一问的因变量/目标函数、可控变量、约束条件和输出格式。",
            "- 优先构造可解释的基线模型，再根据数据规模引入非线性、优化或机器学习模型。",
            "- 评价指标建议同时覆盖拟合精度、泛化能力、稳定性、可解释性和竞赛论文可呈现性。",
            "",
            "## 6. 变量与符号初稿",
            "- `t`：时间、阶段或观测序号。",
            "- `x_i`：第 `i` 个对象、样本或区域的解释变量向量。",
            "- `y_i`：待解释、预测或评价的目标量。",
            "- `theta`：模型参数集合，需要通过数据估计或约束优化确定。",
            "- `E`：误差项或残差，用于诊断模型可靠性。",
            "",
            "## 7. 约束、假设与风险",
            "- 假设题面附件中的数据口径一致；若存在缺失、异常或单位混用，需要先做清洗记录。",
            "- 若 PDF 无法抽取正文，可能遗漏题目细节，需人工补充题面文本或 OCR 结果。",
            "- 若数据表字段名不完整，后续建模前必须确认字段含义、单位和取值范围。",
            "- 结果解释需要避免只给算法输出，应给出机理解释、误差分析和可复现代码。",
            "",
            "## 8. 推荐建模路线",
            "- 第一步：整理题面目标，建立问题-数据-输出三列表，补齐变量单位。",
            "- 第二步：完成探索性数据分析，包括分布、相关性、缺失值、异常点和时间/空间结构。",
            "- 第三步：实现一个稳健基线模型，并保存中间结果到 `code/outputs/`。",
            "- 第四步：围绕每一问迭代增强模型，形成可写入论文的公式、图表和结论。",
            "",
            "## 9. 需要人工确认的问题",
            "- 题面中是否存在必须遵循的格式、图表或提交文件要求？",
            "- 附件字段的单位、含义和数据采集口径是否已有说明？",
            "- 评分更看重预测精度、机理解释、优化结果，还是政策/管理建议？",
            "- 是否允许使用外部数据或仅能使用附件数据？",
            "",
            "## 10. 下一步",
            "- 人工批准本分析后，进入 `comp-modeling`，输出 `MODELING_REPORT.md`。",
            "- 如以上任务拆解不符合题意，请在检查点提交反馈并重跑本步骤。",
            "",
        ]
    )


def _render_extracted_text(title: str, materials: list[dict[str, Any]]) -> str:
    lines = [f"# Extracted Source Text: {title}", ""]
    for item in materials:
        lines.extend([f"## {item['path']}", "", f"- type: {item['kind']}", f"- size: {_human_size(item['size'])}"])
        if item.get("notes"):
            lines.append("- notes: " + "；".join(item["notes"]))
        if item.get("text"):
            lines.extend(["", "```text", str(item["text"])[:30000], "```"])
        if item.get("tables"):
            lines.extend(["", "### Table Preview", "```json", json.dumps(item["tables"], ensure_ascii=False, indent=2)[:20000], "```"])
        lines.append("")
    return "\n".join(lines)


def _extract_tasks(text: str) -> list[str]:
    tasks: list[str] = []
    compact = re.sub(r"\s+", " ", text)
    anchors = list(re.finditer(r"(?:问题|任务)\s*[一二三四五六七八九十\d]+\s*[：:]", compact))
    if anchors:
        for index, anchor in enumerate(anchors[:8]):
            end = anchors[index + 1].start() if index + 1 < len(anchors) else min(len(compact), anchor.start() + 700)
            candidate = compact[anchor.start() : end].strip(" ：:;；。")
            if len(candidate) > 360:
                candidate = candidate[:360].rstrip() + "..."
            if candidate and candidate not in tasks:
                tasks.append(candidate)
        return tasks

    patterns = [
        r"(?:请|要求|需要).{0,20}(?:建立|分析|预测|评价|优化|求解|给出)[^\n。；]{8,220}",
        r"第\s*[一二三四五六七八九十\d]+\s*问[^\n。；]{8,220}",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, compact):
            candidate = _clean_text(match.group(0)).strip(" ：:;；。")
            if candidate and candidate not in tasks:
                tasks.append(candidate)
            if len(tasks) >= 8:
                return tasks
    return tasks


def _extract_keywords(text: str) -> list[str]:
    candidates = [
        "预测",
        "优化",
        "评价",
        "分类",
        "聚类",
        "回归",
        "时间序列",
        "机理",
        "生长",
        "稳定性",
        "灵敏度",
        "约束",
        "仿真",
        "相关性",
        "显著性",
        "误差",
        "风险",
    ]
    return [word for word in candidates if word in text]


def _infer_problem_type(text: str, title: str) -> str:
    source = title + "\n" + text
    if any(word in source for word in ["生长", "机理", "微分方程", "规律"]):
        return "机理建模与参数估计类"
    if any(word in source for word in ["优化", "最优", "路径", "调度", "规划"]):
        return "优化决策类"
    if any(word in source for word in ["预测", "趋势", "时间序列", "未来"]):
        return "预测分析类"
    if any(word in source for word in ["评价", "指标体系", "综合评分"]):
        return "综合评价类"
    if any(word in source for word in ["分类", "识别", "聚类", "数据挖掘"]):
        return "数据挖掘类"
    return "综合建模类"


def _guess_headers(rows: list[list[str]]) -> list[str]:
    if not rows:
        return []
    for row in rows[:3]:
        non_empty = [cell for cell in row if cell]
        if len(non_empty) >= 2 and sum(_looks_numeric(cell) for cell in non_empty) <= len(non_empty) // 2:
            return non_empty
    return [f"列{i + 1}" for i in range(max(len(row) for row in rows))]


def _kind_for_suffix(suffix: str) -> str:
    if suffix in PDF_SUFFIXES:
        return "题面/文档 PDF"
    if suffix in EXCEL_SUFFIXES:
        return "Excel 数据附件"
    if suffix in {".csv", ".tsv"}:
        return "表格文本数据"
    if suffix in TEXT_SUFFIXES:
        return "文本材料"
    return "未知/二进制材料"


def _clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _cell_to_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return text[:80]


def _looks_numeric(value: str) -> bool:
    try:
        float(value.replace(",", ""))
        return True
    except Exception:
        return False


def _human_size(size: int) -> str:
    units = ["B", "KB", "MB", "GB"]
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{size} B"
