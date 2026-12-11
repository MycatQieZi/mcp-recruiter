"""Interactive TUI — guided job description creation via Rich prompts.

Walks the user through creating a job description step by step,
then saves it as a YAML file ready for the pipeline.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, IntPrompt, Prompt

console = Console()


# ── Step builders ────────────────────────────────────────

def _ask_title() -> str:
    return Prompt.ask(
        "[bold cyan]1. 职位名称[/bold cyan]\n  给这次招聘起个简短的名字（如：文件系统 MCP 服务器）",
        default="MCP 工具招聘",
    )


def _ask_problem_statement() -> str:
    console.print()
    return Prompt.ask(
        "[bold cyan]2. 需求描述[/bold cyan]\n  用几句话描述你想解决什么问题",
        default="需要一个能够提供工具调用能力的 MCP 服务器",
    )


def _ask_capabilities(kind: str, examples: str) -> list[str]:
    console.print()
    raw = Prompt.ask(
        f"[bold cyan]3. {kind}[/bold cyan]\n  输入关键词，以逗号分隔\n  {examples}",
        default="",
    )
    return [c.strip() for c in raw.split(",") if c.strip()]


def _ask_hard_requirements() -> dict:
    console.print()
    console.print(
        Panel(
            "[bold cyan]4. 硬性过滤条件[/bold cyan]\n"
            "不满足任一条件的候选人将被直接淘汰。\n"
            "留空或输入 0 表示不限制。",
            border_style="cyan",
        )
    )

    min_stars = IntPrompt.ask(
        "  最低 GitHub Stars 数",
        default=0,
        show_default=True,
    )
    max_days = IntPrompt.ask(
        "  最大未更新天数（0=不限）",
        default=365,
        show_default=True,
    )
    min_tools = IntPrompt.ask(
        "  最少提供工具数（0=不限）",
        default=0,
        show_default=True,
    )
    require_license = Confirm.ask(
        "  是否要求必须有开源许可证?",
        default=False,
    )

    return {
        "min_stars": min_stars if min_stars > 0 else None,
        "max_days_since_update": max_days if max_days > 0 else None,
        "min_tool_count": min_tools if min_tools > 0 else None,
        "require_license": require_license,
    }


def _ask_top_n() -> int:
    console.print()
    return IntPrompt.ask(
        "[bold cyan]5. 笔试入围人数[/bold cyan]\n  初试通过后，多少人进入笔试环节？",
        default=5,
        show_default=True,
    )


def _ask_scoring_preset() -> str:
    console.print()
    console.print("[bold cyan]6. 评分权重策略[/bold cyan]")

    presets = {
        "1": ("balanced", "均衡 — 能力/健康/生态/测试 各占 25%"),
        "2": ("perf_first", "性能优先 — 测试表现占 50%"),
        "3": ("community_first", "社区优先 — 健康度和生态各占 30%"),
        "4": ("quick_scan", "快速筛选 — 能力匹配占 60%，适合海选阶段"),
    }

    for key, (name, desc) in presets.items():
        console.print(f"  [bold]{key}[/bold]. {desc}")

    choice = Prompt.ask("  选择策略", choices=["1", "2", "3", "4"], default="1")
    return presets[choice][0]


def _ask_search_query() -> str:
    console.print()
    query = Prompt.ask(
        "[bold cyan]7. 搜索关键词[/bold cyan]\n  用于在市场中搜索候选方案的关键词（英文效果更好）",
        default="mcp server",
    )
    return query


def _ask_output_path(default_name: str) -> str:
    console.print()
    return Prompt.ask(
        "[bold cyan]8. 保存路径[/bold cyan]\n  生成的 YAML 文件保存位置",
        default=f"examples/{default_name}.yaml",
    )


# ── Main interactive flow ────────────────────────────────

def interactive_create_job(
    output_path: str | None = None,
    use_smart: bool = False,
) -> str:
    """Run the full interactive job creation workflow.

    Args:
        output_path: Where to save the generated YAML.
        use_smart: If True, use LLM-assisted smart generation.

    Returns the path to the generated YAML file and metadata dict.
    """
    if use_smart:
        return _smart_create_job(output_path)
    return _manual_create_job(output_path)


def _smart_create_job(output_path: str | None = None) -> tuple[str, dict]:
    """LLM-assisted smart JD creation from a single natural language description."""
    import asyncio

    console.print()
    console.rule("[bold green]智能创建招聘职位 — AI 辅助生成[/bold green]")
    console.print(
        "[dim]只需用自然语言描述你的需求，AI 将自动生成完整的职位描述[/dim]"
    )
    console.print()

    user_desc = Prompt.ask(
        "[bold cyan]请描述你的需求[/bold cyan]\n  用自然语言描述你想找什么样的技术方案",
    )

    if not user_desc.strip():
        console.print("[yellow]需求描述不能为空，已取消[/yellow]")
        return "", {}

    # Initialize LLM client
    from ..core.config import load_config
    from ..core.llm_client import LLMClient
    from .jd_llm_generator import JobDescriptionGenerator

    config = load_config()
    llm = LLMClient(
        api_key=config.openai_api_key,
        model=config.openai_model,
        base_url=config.openai_base_url,
    )

    if not llm.available:
        console.print("[red]OPENAI_API_KEY 未设置，无法使用智能模式[/red]")
        console.print("[yellow]切换到手动模式...[/yellow]")
        return _manual_create_job(output_path)

    console.print("[dim]正在调用 AI 生成职位描述...[/dim]")

    try:
        generator = JobDescriptionGenerator(llm)
        job, search_queries = asyncio.run(generator.generate(user_desc))
    except Exception as e:
        console.print(f"[red]AI 生成失败: {e}[/red]")
        console.print("[yellow]切换到手动模式...[/yellow]")
        return _manual_create_job(output_path)

    # Preview
    console.print()
    console.rule("[bold]AI 生成的职位描述预览[/bold]")

    yaml_content = generator.build_yaml(job, search_queries, user_desc)
    console.print(Panel(yaml_content, border_style="yellow", title="预览"))

    # Allow user to edit
    confirmed = Confirm.ask(
        "\n[bold]是否确认此职位描述？[/bold]",
        default=True,
    )
    if not confirmed:
        console.print("[yellow]已取消，切换到手动模式...[/yellow]")
        return _manual_create_job(output_path)

    # Save
    safe_name = job.title.lower().replace(" ", "_").replace("/", "_")[:40]
    if not output_path:
        output_path = f"examples/{safe_name}.yaml"

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml_content, encoding="utf-8")
    console.print(f"[green]已保存到: {out.resolve()}[/green]")

    # Return primary search query (use first capability keywords)
    caps = job.required_capabilities[:5]
    primary_query = " ".join(caps) if caps else "mcp server"
    return str(out.resolve()), {"search_query": primary_query}


def _manual_create_job(output_path: str | None = None) -> tuple[str, dict]:
    console.print()
    console.rule("[bold green]创建招聘职位 — 交互式引导[/bold green]")
    console.print(
        "[dim]按提示逐步填写需求，每步可输入 'b' 返回上一步[/dim]"
    )
    console.print()

    # Step data store
    data: dict = {
        "title": "MCP 工具招聘",
        "problem": "需要一个能够提供工具调用能力的 MCP 服务器",
        "required_caps": [],
        "preferred_caps": [],
        "hard_req": {},
        "top_n": 5,
        "preset_name": "balanced",
        "search_query": "mcp server",
    }

    steps = [
        ("title", "1. 职位名称"),
        ("problem", "2. 需求描述"),
        ("required_caps", "3. 必需能力"),
        ("preferred_caps", "3b. 加分能力"),
        ("hard_req", "4. 硬性条件"),
        ("top_n", "5. 候选人数"),
        ("preset_name", "6. 评分策略"),
        ("search_query", "7. 搜索关键词"),
    ]

    step_idx = 0
    while step_idx < len(steps):
        key, label = steps[step_idx]

        if key == "title":
            data["title"] = _ask_title()
        elif key == "problem":
            data["problem"] = _ask_problem_statement()
        elif key == "required_caps":
            data["required_caps"] = _ask_capabilities(
                "必需能力", "例: file, search, filesystem, database (英文)",
            )
        elif key == "preferred_caps":
            data["preferred_caps"] = _ask_capabilities(
                "加分能力（可跳过）", "例: write, directory, wildcard",
            )
        elif key == "hard_req":
            data["hard_req"] = _ask_hard_requirements()
        elif key == "top_n":
            data["top_n"] = _ask_top_n()
        elif key == "preset_name":
            data["preset_name"] = _ask_scoring_preset()
        elif key == "search_query":
            data["search_query"] = _ask_search_query()

        step_idx += 1

        # Offer back navigation if not first step
        if step_idx < len(steps) and step_idx > 0:
            go_back = Prompt.ask(
                "  [dim]输入 b 返回上一步，或按 Enter 继续[/dim]",
                default="",
            )
            if go_back.strip().lower() == "b":
                step_idx = max(0, step_idx - 2)  # -2 because we already incremented
                console.print("[yellow]← 返回上一步[/yellow]")

    # Use collected data
    title = data["title"]
    problem = data["problem"]
    required_caps = data["required_caps"]
    preferred_caps = data["preferred_caps"]
    hard_req = data["hard_req"]
    top_n = data["top_n"]
    preset_name = data["preset_name"]
    search_query = data["search_query"]
    safe_name = title.lower().replace(" ", "_").replace("/", "_")[:40]

    # Step 8: Output path
    if not output_path:
        output_path = _ask_output_path(safe_name)

    # ── Preview ──
    console.print()
    console.rule("[bold]预览 — 即将生成的 YAML 内容[/bold]")

    yaml_content = _build_yaml(
        title=title,
        problem=problem,
        required_caps=required_caps,
        preferred_caps=preferred_caps,
        hard_req=hard_req,
        top_n=top_n,
        preset_name=preset_name,
        search_query=search_query,
    )

    console.print(Panel(yaml_content, border_style="yellow", title="预览"))

    confirmed = Confirm.ask(
        "\n[bold]确认生成此文件？[/bold]",
        default=True,
    )
    if not confirmed:
        console.print("[yellow]已取消[/yellow]")
        return "", {}

    # Write
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml_content, encoding="utf-8")
    console.print(f"[green]已保存到: {out.resolve()}[/green]")

    _metadata = {"search_query": search_query}
    return str(out.resolve()), _metadata


def _build_yaml(
    title: str,
    problem: str,
    required_caps: list[str],
    preferred_caps: list[str],
    hard_req: dict,
    top_n: int,
    preset_name: str,
    search_query: str,
) -> str:
    """Assemble the YAML content string."""
    caps_yaml = "\n".join(f'  - "{c}"' for c in required_caps) if required_caps else "  []"
    pref_yaml = "\n".join(f'  - "{c}"' for c in preferred_caps) if preferred_caps else "  []"

    # Build hard requirements
    hard_lines = []
    for k, v in hard_req.items():
        if v is not None:
            if isinstance(v, bool):
                hard_lines.append(f"  {k}: {'true' if v else 'false'}")
            else:
                hard_lines.append(f"  {k}: {v}")
    hard_yaml = "\n".join(hard_lines) if hard_lines else "  {}"

    return f"""# Generated by MCP Recruiter interactive TUI
# Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

title: "{title}"

problem_statement: >
  {problem}

# TUI search query used
# search_query: {search_query}

required_capabilities:
{caps_yaml}

preferred_capabilities:
{pref_yaml}

hard_requirements:
{hard_yaml}

top_n_candidates: {top_n}

scoring_weights:
  preset: {preset_name}

test_scenarios:
  - name: "基本调用测试"
    description: "验证工具能够被正常调用"
    test_cases:
      - name: "列举可用工具"
        mcp_tool_name: "tools/list"
        expected_behavior: "no_error"
"""


def _generate_default_test_scenarios(capabilities: list[str]) -> list[dict]:
    """Generate sensible default test scenarios based on declared capabilities."""
    scenarios = []

    # Always add a basic tools/list test
    scenarios.append({
        "name": "基本功能验证",
        "description": "验证 MCP 工具的基本调用能力",
        "test_cases": [
            {
                "name": "列举所有工具",
                "mcp_tool_name": "tools/list",
                "expected_behavior": "no_error",
            },
        ],
        "timeout_seconds": 30,
        "max_retries": 2,
    })

    return scenarios
