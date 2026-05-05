from __future__ import annotations

from .models import CheckpointType, StepDef, TemplateDef


ZH_COMP_STEPS = [
    StepDef(
        skill_name="comp-prob-analysis",
        display_name="赛题分析",
        output_files=["PROBLEM_ANALYSIS.md"],
        main_output_file="PROBLEM_ANALYSIS.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="comp-modeling",
        display_name="建模求解",
        output_files=["MODELING_REPORT.md"],
        main_output_file="MODELING_REPORT.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.FEEDBACK,
    ),
    StepDef(
        skill_name="comp-code",
        display_name="编程实现",
        output_files=["code/main.py", "RESULTS.md"],
        main_output_file="RESULTS.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="paper-figure",
        display_name="图表生成",
        output_files=["figures/latex_includes.tex"],
        main_output_file="figures/latex_includes.tex",
    ),
    StepDef(
        skill_name="comp-paper-zh",
        display_name="中文竞赛论文",
        output_files=["paper/main.tex"],
        main_output_file="paper/main.tex",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="comp-compile-zh",
        display_name="编译与合规检查",
        output_files=["paper/main.pdf", "paper/COMPILE_REPORT.md"],
        main_output_file="paper/COMPILE_REPORT.md",
    ),
]

EN_COMP_STEPS = [
    StepDef(
        skill_name="comp-prob-analysis",
        display_name="Problem Analysis",
        output_files=["PROBLEM_ANALYSIS.md"],
        main_output_file="PROBLEM_ANALYSIS.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="comp-modeling",
        display_name="Modeling & Solution",
        output_files=["MODELING_REPORT.md"],
        main_output_file="MODELING_REPORT.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.FEEDBACK,
    ),
    StepDef(
        skill_name="comp-code",
        display_name="Programming",
        output_files=["code/main.py", "RESULTS.md"],
        main_output_file="RESULTS.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="paper-figure",
        display_name="Figure Generation",
        output_files=["figures/latex_includes.tex"],
        main_output_file="figures/latex_includes.tex",
    ),
    StepDef(
        skill_name="comp-paper-en",
        display_name="English Paper",
        output_files=["paper/main.tex"],
        main_output_file="paper/main.tex",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="comp-compile-en",
        display_name="Compile",
        output_files=["paper/main.pdf", "paper/COMPILE_REPORT.md"],
        main_output_file="paper/COMPILE_REPORT.md",
    ),
]

STATS_STEPS = [
    StepDef(
        skill_name="stats-planning",
        display_name="选题与数据规划",
        output_files=["PROBLEM_ANALYSIS.md"],
        main_output_file="PROBLEM_ANALYSIS.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="stats-analysis",
        display_name="统计分析与建模",
        output_files=["MODELING_REPORT.md", "RESULTS.md"],
        main_output_file="MODELING_REPORT.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.FEEDBACK,
    ),
    StepDef(
        skill_name="paper-figure",
        display_name="图表生成",
        output_files=["figures/latex_includes.tex"],
        main_output_file="figures/latex_includes.tex",
    ),
    StepDef(
        skill_name="comp-paper-zh",
        display_name="统计建模论文",
        output_files=["paper/main.tex"],
        main_output_file="paper/main.tex",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="comp-compile-zh",
        display_name="编译与合规检查",
        output_files=["paper/main.pdf", "paper/COMPILE_REPORT.md"],
        main_output_file="paper/COMPILE_REPORT.md",
    ),
]

TEDDY_STEPS = [
    StepDef(
        skill_name="comp-prob-analysis",
        display_name="赛题分析",
        output_files=["PROBLEM_ANALYSIS.md"],
        main_output_file="PROBLEM_ANALYSIS.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="data-mining-modeling",
        display_name="数据挖掘与建模",
        output_files=["MODELING_REPORT.md"],
        main_output_file="MODELING_REPORT.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.FEEDBACK,
    ),
    StepDef(
        skill_name="comp-code",
        display_name="编程实现",
        output_files=["code/main.py", "RESULTS.md"],
        main_output_file="RESULTS.md",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="paper-figure",
        display_name="图表生成",
        output_files=["figures/latex_includes.tex"],
        main_output_file="figures/latex_includes.tex",
    ),
    StepDef(
        skill_name="comp-paper-zh",
        display_name="论文撰写",
        output_files=["paper/main.tex"],
        main_output_file="paper/main.tex",
        has_checkpoint=True,
        checkpoint_type=CheckpointType.APPROVE,
    ),
    StepDef(
        skill_name="comp-compile-zh",
        display_name="编译与合规检查",
        output_files=["paper/main.pdf", "paper/COMPILE_REPORT.md"],
        main_output_file="paper/COMPILE_REPORT.md",
    ),
]

TEMPLATES: dict[str, TemplateDef] = {
    "comp_cumcm": TemplateDef(template_id="comp_cumcm", display_name="国赛数学建模", pipeline_skill="comp-pipeline-zh", steps=ZH_COMP_STEPS),
    "comp_huawei": TemplateDef(template_id="comp_huawei", display_name="华为杯研究生数学建模", pipeline_skill="comp-pipeline-zh", steps=ZH_COMP_STEPS),
    "comp_mathorcup": TemplateDef(template_id="comp_mathorcup", display_name="MathorCup", pipeline_skill="comp-pipeline-zh", steps=ZH_COMP_STEPS),
    "comp_mcm": TemplateDef(template_id="comp_mcm", display_name="美赛 MCM/ICM", pipeline_skill="comp-pipeline-en", steps=EN_COMP_STEPS),
    "comp_apmcm": TemplateDef(template_id="comp_apmcm", display_name="亚太数学建模", pipeline_skill="comp-pipeline-en", steps=EN_COMP_STEPS),
    "comp_stats": TemplateDef(template_id="comp_stats", display_name="统计建模大赛", pipeline_skill="stats-pipeline", steps=STATS_STEPS),
    "comp_teddy": TemplateDef(template_id="comp_teddy", display_name="泰迪杯数据挖掘挑战赛", pipeline_skill="teddy-pipeline", steps=TEDDY_STEPS),
}


def get_template(template_id: str) -> TemplateDef:
    try:
        return TEMPLATES[template_id]
    except KeyError as exc:
        raise ValueError(f"Unknown workflow template: {template_id}") from exc
