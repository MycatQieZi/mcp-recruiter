"""CLI entry point — build with Typer + Rich."""
import asyncio
import sys
from datetime import datetime
from pathlib import Path

import pydantic
import typer
import yaml
from rich.console import Console
from rich.table import Table

from ..core.config import load_config
from ..core.enums import Stage
from ..core.llm_client import LLMClient
from ..core.logging_config import setup_logging
from ..core.models import (
    HardRequirements,
    JobDescription,
    PipelineReport,
    ScoreWeights,
    TestScenario,
)
from ..core.state import PipelineStateMachine
from ..core.store import PipelineStore
from ..registry.aggregator import RegistryAggregator
from ..registry.query_expander import QueryExpander
from ..reporting.html_render import render_html
from ..reporting.markdown_renderer import save_markdown
from ..reporting.terminal_render import render_report
from ..sandbox.manager import SandboxManager
from ..sandbox.scenario_loader import load_scenarios_from_yaml
from ..sandbox.test_runner import TestRunner
from ..scoring.engine import ScoringEngine
from ..scoring.factors import (
    compute_capability_score,
    compute_ecosystem_score,
    compute_health_score,
)
from ..screening.hard_filter import apply_hard_filters
from ..screening.resume_builder import build_resume
from .interactive import interactive_create_job

app = typer.Typer(
    name="mcp-recruiter",
    help="技术方案招聘系统 — 用 HR 面试流程评估 MCP 工具和方案",
    add_completion=False,
)

console = Console()


def _load_job(job_file: str) -> JobDescription:
    """Load a job description from a YAML file with validation."""
    path = Path(job_file)
    if not path.exists():
        console.print(f"[red]Error: Job file not found: {job_file}[/red]")
        sys.exit(1)

    try:
        raw_text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        line_info = ""
        if hasattr(exc, "problem_mark") and exc.problem_mark is not None:
            line_info = f" (line {exc.problem_mark.line + 1}, column {exc.problem_mark.column + 1})"
        console.print(f"[red]Error: Invalid YAML in {job_file}{line_info}[/red]")
        if exc.problem:
            console.print(f"[red]  {exc.problem}[/red]")
        sys.exit(1)

    if not isinstance(data, dict):
        msg = f"Expected a YAML mapping in {job_file}, got {type(data).__name__}"
        console.print(f"[red]Error: {msg}[/red]")
        sys.exit(1)

    try:
        hard = HardRequirements.model_validate(data.get("hard_requirements", {}))
        weights = ScoreWeights.model_validate(data.get("scoring_weights", {}))
        scenarios_raw = data.get("test_scenarios", [])
        scenarios = [TestScenario.model_validate(s) for s in scenarios_raw] if scenarios_raw else []

        return JobDescription.model_validate({
            "title": data.get("title", "Untitled Job"),
            "problem_statement": data.get("problem_statement", ""),
            "required_capabilities": data.get("required_capabilities", []),
            "preferred_capabilities": data.get("preferred_capabilities", []),
            "hard_requirements": hard,
            "test_scenarios": scenarios,
            "scoring_weights": weights,
            "top_n_candidates": data.get("top_n_candidates", 5),
        })
    except pydantic.ValidationError as exc:
        console.print(f"[red]Error: Invalid job description in {job_file}[/red]")
        for error in exc.errors():
            field_path = " -> ".join(str(loc) for loc in error["loc"])
            console.print(f"  [yellow]{field_path}[/yellow]: {error['msg']}")
        sys.exit(1)


def _extract_search_query_from_yaml(job_file: str) -> str:
    """Extract the search_query hint embedded in YAML comments."""
    try:
        text = Path(job_file).read_text(encoding="utf-8")
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("# search_query:"):
                return stripped.split(":", 1)[1].strip()
    except Exception:
        pass
    return ""


@app.command()
def create_job(
    output: str | None = typer.Option(None, "--output", "-o", help="Output YAML file path"),
    smart: bool = typer.Option(
        False, "--smart", help="Use LLM to intelligently generate job description",
    ),
):
    """交互式创建招聘职位: 通过 TUI 问答式生成 job_description.yaml.

    或使用 --smart 由 AI 智能生成.
    """
    path, meta = interactive_create_job(output_path=output, use_smart=smart)
    if not path:
        return
    run_now = typer.confirm("\n是否立即运行招聘流程?", default=True)
    if run_now:
        _run_pipeline(path, None, False, meta.get("search_query", ""), report_format="html")


@app.command()
def run(
    job_file: str | None = typer.Option(
        None, "--job", "-j",
        help="Job description YAML file path (leave empty for interactive creation)",
    ),
    config_file: str | None = typer.Option(None, "--config", "-c", help="Config file path"),
    skip_test: bool = typer.Option(False, "--skip-test", help="Skip sandbox testing stage"),
    search_query: str = typer.Option("", "--query", "-q", help="Additional search query terms"),
    smart: bool = typer.Option(
        False, "--smart",
        help="Use LLM to intelligently generate JD and expand search queries",
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose logging output"),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Preview JD and search plan without executing",
    ),
    report_format: str = typer.Option(
        "html", "--format", "-f",
        help="Report output format: html, md, or both (comma-separated)",
    ),
):
    """Run the full hiring pipeline (Sea -> Screen -> Written -> Interview).

    If no --job is provided, launches interactive TUI to create one first.
    Use --smart for LLM-assisted JD generation and intelligent search.
    """
    setup_logging(verbose=verbose)

    if not job_file:
        if smart:
            console.print("[bold yellow]未指定职位文件，启动 AI 智能创建向导...[/bold yellow]")
        else:
            console.print("[bold yellow]未指定职位文件，启动交互式创建向导...[/bold yellow]")
        path, _meta = interactive_create_job(output_path=None, use_smart=smart)
        if not path:
            console.print("[yellow]已取消[/yellow]")
            return
        # Extract the search query the user entered during TUI
        search_query = search_query or _meta.get("search_query", "")
        job_file = path

    _run_pipeline(
        job_file, config_file, skip_test, search_query,
        use_smart=smart, dry_run=dry_run, report_format=report_format,
    )


async def _run_search_phase(expander, aggregator, job, search_query):
    """Run all async search steps in a single event loop with Rich Progress."""
    from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn

    search_variants = await expander.expand(job)

    # Track progress per source
    source_status: dict[str, str] = {}
    source_counts: dict[str, int] = {}

    def progress_callback(source: str, status: str, count: int):
        source_status[source] = status
        source_counts[source] = count

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        console=console,
    ) as progress:
        task = progress.add_task("搜索候选人...", total=len(aggregator.sources))

        # Wrap callback to update progress bar
        def wrapped_callback(source: str, status: str, count: int):
            progress_callback(source, status, count)
            if status in ("done", "cached", "failed"):
                progress.update(task, advance=1)
                status_icon = {"done": "✓", "cached": "⚡", "failed": "✗"}.get(status, "?")
                progress.console.print(
                    f"  {status_icon} {source}: {count} candidates"
                )

        candidates = await aggregator.search_with_variants(
            search_variants, progress=wrapped_callback
        )

        # If multi-variant search returned few results, fall back to basic search
        if len(candidates) < 5:
            console.print(
                "[yellow]Multi-variant search returned few results, "
                "trying basic search...[/yellow]"
            )
            basic_candidates = await aggregator.search(
                search_query, progress=wrapped_callback
            )
            seen_ids = {c.identifier for c in candidates}
            for c in basic_candidates:
                if c.identifier not in seen_ids:
                    seen_ids.add(c.identifier)
                    candidates.append(c)

    return search_variants, candidates


def _run_pipeline(
    job_file: str,
    config_file: str | None,
    skip_test: bool,
    search_query: str,
    use_smart: bool = False,
    dry_run: bool = False,
    report_format: str = "html",
):
    config = load_config(config_file)
    store = PipelineStore(config.data_dir)
    sm = PipelineStateMachine()

    console.print("[bold green]正在启动 MCP 技术方案招聘流程...[/bold green]")
    console.print()

    # Load job description
    job = _load_job(job_file)

    # Fallback search query: from YAML hint -> command line -> capabilities
    if not search_query:
        search_query = _extract_search_query_from_yaml(job_file)
    if not search_query:
        caps = job.required_capabilities[:3]
        search_query = " ".join(caps) if caps else "mcp server"

    # ── Dry-run: print plan and exit ──
    if dry_run:
        console.rule("[bold cyan]Dry Run — 招聘计划预览[/bold cyan]")
        console.print()

        # JD summary
        jd_table = Table(title="职位描述 (Job Description)")
        jd_table.add_column("字段", style="bold")
        jd_table.add_column("值")
        jd_table.add_row("职位", job.title)
        jd_table.add_row("问题描述", job.problem_statement or "[dim]未提供[/dim]")
        jd_table.add_row(
            "必需技能",
            ", ".join(job.required_capabilities) if job.required_capabilities else "[dim]无[/dim]",
        )
        jd_table.add_row(
            "加分技能",
            ", ".join(job.preferred_capabilities)
            if job.preferred_capabilities
            else "[dim]无[/dim]",
        )
        jd_table.add_row("Top N 候选人", str(job.top_n_candidates))
        console.print(jd_table)
        console.print()

        # Hard requirements
        hr = job.hard_requirements
        hr_table = Table(title="硬性要求 (Hard Requirements)")
        hr_table.add_column("条件", style="bold")
        hr_table.add_column("值")
        min_stars_val = str(hr.min_stars) if hr.min_stars is not None else "[dim]不限[/dim]"
        hr_table.add_row("最低 Stars", min_stars_val)
        days_val = (
            str(hr.max_days_since_update)
            if hr.max_days_since_update is not None
            else "[dim]不限[/dim]"
        )
        hr_table.add_row("最近更新天数", days_val)
        transports_val = (
            ", ".join(t.value for t in hr.required_transports)
            if hr.required_transports
            else "[dim]不限[/dim]"
        )
        hr_table.add_row("必需传输协议", transports_val)
        tools_val = (
            str(hr.min_tool_count)
            if hr.min_tool_count is not None
            else "[dim]不限[/dim]"
        )
        hr_table.add_row("最低工具数", tools_val)
        hr_table.add_row("需要 License", "是" if hr.require_license else "否")
        console.print(hr_table)
        console.print()

        # Scoring weights
        w = job.scoring_weights
        preset_label = w.preset.value if w.preset else "自定义"
        sw_table = Table(title=f"评分权重 (Preset: {preset_label})")
        sw_table.add_column("维度", style="bold")
        sw_table.add_column("权重", justify="right")
        sw_table.add_row("能力 (capability)", f"{w.capability:.2f}")
        sw_table.add_row("健康 (health)", f"{w.health:.2f}")
        sw_table.add_row("生态 (ecosystem)", f"{w.ecosystem:.2f}")
        sw_table.add_row("测试 (test)", f"{w.test:.2f}")
        console.print(sw_table)
        console.print()

        # Search plan
        search_table = Table(title="搜索计划 (Search Plan)")
        search_table.add_column("配置项", style="bold")
        search_table.add_column("值")
        search_table.add_row("搜索关键词", search_query)
        gh_status = "[green]enabled[/green]" if config.github_token else "[red]no token[/red]"
        search_table.add_row("GitHub", gh_status)
        web_status = (
            "[green]enabled[/green]" if config.search_web_enabled else "[red]disabled[/red]"
        )
        search_table.add_row("Web Search", web_status)
        awesome_status = (
            "[green]enabled[/green]"
            if config.search_awesome_enabled
            else "[red]disabled[/red]"
        )
        search_table.add_row("Awesome Lists", awesome_status)
        pypi_status = (
            "[green]enabled[/green]" if config.search_pypi_enabled else "[red]disabled[/red]"
        )
        search_table.add_row("PyPI", pypi_status)
        llm_status = (
            "[green]enabled[/green]"
            if config.search_use_llm_expansion
            else "[red]disabled[/red]"
        )
        search_table.add_row("LLM 查询扩展", llm_status)
        console.print(search_table)
        console.print()

        # Test scenarios
        if job.test_scenarios:
            ts_table = Table(title=f"测试场景 ({len(job.test_scenarios)} 个)")
            ts_table.add_column("#", justify="right")
            ts_table.add_column("名称")
            ts_table.add_column("用例数", justify="right")
            for i, ts in enumerate(job.test_scenarios, 1):
                ts_table.add_row(str(i), ts.name, str(len(ts.test_cases)))
            console.print(ts_table)
        else:
            console.print("[dim]未定义测试场景 — 将从 YAML 自动加载或跳过笔试[/dim]")

        console.print()
        console.print("[bold cyan]Dry run 完成，未执行任何搜索、筛选或文件写入。[/bold cyan]")
        return

    # ── Stage 1: Sea Selection ──
    console.rule("[bold blue]1/4 海选 — 搜索候选方案[/bold blue]")
    sm.set_result(Stage.SEA, {"status": "running"})

    aggregator = RegistryAggregator(
        cache_dir=f"{config.data_dir}/cache",
        github_token=config.github_token,
        enable_web=config.search_web_enabled,
        enable_awesome=config.search_awesome_enabled,
        enable_pypi=config.search_pypi_enabled,
    )

    # Initialize LLM for query expansion if enabled
    llm = LLMClient(
        api_key=config.openai_api_key,
        model=config.openai_model,
        base_url=config.openai_base_url,
    )
    expander = QueryExpander(llm)

    # Generate search query variants via LLM expansion or fallback
    if config.search_use_llm_expansion and llm.available:
        console.print("[dim]Using LLM to expand search queries...[/dim]")
    else:
        console.print("[dim]Using fallback search query expansion[/dim]")

    # Run all async search steps in a single event loop
    search_variants, candidates = asyncio.run(
        _run_search_phase(expander, aggregator, job, search_query)
    )
    n_variants = len(search_variants)
    msg = f"[dim]Generated {n_variants} search query variants across multiple sources[/dim]"
    console.print(msg)

    console.print(f"[green]Found {len(candidates)} candidates from registries[/green]")

    if not candidates:
        console.print("[yellow]No candidates found. Try broadening search criteria.[/yellow]")
        return

    # Build resumes
    resumes = [build_resume(c) for c in candidates]
    store.save_resumes([r.model_dump(mode="json") for r in resumes])
    sm.set_result(Stage.SEA, {"candidates": len(candidates), "status": "complete"})

    # Show summary table
    table = Table(title=f"海选结果 — {len(candidates)} 位候选人")
    table.add_column("#", justify="right")
    table.add_column("名称")
    table.add_column("来源")
    table.add_column("Stars", justify="right")
    table.add_column("简介")
    for i, r in enumerate(resumes[:10], 1):
        table.add_row(str(i), r.display_name, r.source, str(r.health.stars), r.one_line_pitch[:60])
    console.print(table)

    sm.advance()

    # ── Stage 2: Initial Screening ──
    console.rule("[bold blue]2/4 初试 — 筛选候选方案[/bold blue]")

    passed_resumes = []
    for resume in resumes:
        result = apply_hard_filters(resume, job.hard_requirements)
        if result.passed:
            passed_resumes.append(resume)
        else:
            console.print(f"[red]X[/red] {resume.display_name} - {result.reason}")

    console.print(f"[green]Hard filter: {len(passed_resumes)}/{len(resumes)} passed[/green]")

    # Score and rank — use weights from JD config (preset or custom)
    weights = job.scoring_weights
    if weights.preset:
        console.print(f"[dim]评分策略: {weights.preset.value}[/dim]")
    else:
        console.print("[dim]评分策略: 自定义权重[/dim]")

    scored_cards = []
    for resume in passed_resumes:
        cap = compute_capability_score(resume, job)
        health = compute_health_score(resume)
        eco = compute_ecosystem_score(resume)
        composite = (
            cap * weights.capability
            + health * weights.health
            + eco * weights.ecosystem
        )
        scored_cards.append((resume, cap, health, eco, composite))

    scored_cards.sort(key=lambda x: x[4], reverse=True)
    top_n = min(job.top_n_candidates, len(scored_cards))
    shortlisted = scored_cards[:top_n]

    # Display screening results
    screen_table = Table(title=f"初试结果 — Top {top_n}")
    screen_table.add_column("排名", justify="right")
    screen_table.add_column("名称")
    screen_table.add_column("能力", justify="right")
    screen_table.add_column("健康", justify="right")
    screen_table.add_column("生态", justify="right")
    for i, (r, cap, health, eco, comp) in enumerate(shortlisted, 1):
        color = "green" if comp >= 0.7 else ("yellow" if comp >= 0.4 else "red")
        screen_table.add_row(
            f"#{i}", r.display_name,
            f"[{color}]{cap:.2f}[/{color}]",
            f"{health:.2f}", f"{eco:.2f}"
        )
    console.print(screen_table)

    shortlisted_resumes = [r for r, *_ in shortlisted]
    sm.set_result(Stage.SCREEN, {"passed": len(shortlisted), "status": "complete"})
    sm.advance()

    # ── Stage 3: Written Test ──
    if skip_test:
        console.print("[yellow]3/4 笔试 — 已跳过[/yellow]")
        test_results_map = {}
    else:
        console.rule("[bold blue]3/4 笔试 — 沙盒测试[/bold blue]")

        sandbox = SandboxManager(
            workspace_dir=config.workspace_dir,
            timeout_seconds=config.sandbox_timeout_seconds,
            memory_limit_mb=config.sandbox_memory_limit_mb,
            network_mode=config.sandbox_network_mode,
        )
        runner = TestRunner(sandbox)

        test_scenarios = job.test_scenarios
        if not test_scenarios:
            try:
                test_scenarios = load_scenarios_from_yaml(job_file)
            except Exception:
                pass

        if not test_scenarios:
            console.print("[yellow]No test scenarios defined. Skipping written test.[/yellow]")
            test_results_map = {}
        else:
            n_cands = len(shortlisted_resumes)
            n_scenarios = len(test_scenarios)
            console.print(f"Testing {n_cands} candidates against {n_scenarios} scenarios...")
            test_results_map = runner.run_all(shortlisted_resumes, test_scenarios)

            # Display test summary
            test_table = Table(title="笔试结果")
            test_table.add_column("候选人")
            test_table.add_column("通过率", justify="right")
            test_table.add_column("P95延迟", justify="right")
            test_table.add_column("质量分", justify="right")
            for r in shortlisted_resumes:
                results = test_results_map.get(str(r.candidate_id), [])
                if results:
                    avg_success = sum(t.success_rate for t in results) / len(results)
                    avg_p95 = sum(t.p95_latency_ms for t in results) / len(results)
                    avg_quality = sum(t.output_quality_score for t in results) / len(results)
                    test_table.add_row(
                        r.display_name,
                        f"{avg_success:.0%}",
                        f"{avg_p95:.0f}ms",
                        f"{avg_quality:.2f}"
                    )
                else:
                    na = "[dim]N/A[/dim]"
                    test_table.add_row(r.display_name, na, na, na)
            console.print(test_table)

            runner.cleanup()

    sm.set_result(Stage.WRITTEN, {"tested": len(shortlisted), "status": "complete"})
    sm.advance()

    # ── Stage 4: Final Interview ──
    console.rule("[bold blue]4/4 终面 — 生成报告[/bold blue]")

    engine = ScoringEngine()
    score_cards = engine.compute_score_cards(shortlisted_resumes, test_results_map, job)
    store.save_score_cards([c.model_dump(mode="json") for c in score_cards])

    report = PipelineReport(
        job_id=job.id,
        job_title=job.title,
        score_cards=score_cards,
        generated_at=datetime.now(),
        total_candidates_discovered=len(candidates),
        total_screened=len(shortlisted),
        total_tested=len(shortlisted) if not skip_test and test_results_map else 0,
        recommendation=score_cards[0].display_name if score_cards else "",
        runner_up=score_cards[1].display_name if len(score_cards) > 1 else "",
    )

    # Terminal report
    render_report(report)

    # Generate reports in requested formats
    reports_dir = Path(config.reports_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    formats = [f.strip().lower() for f in report_format.split(",")]

    if "html" in formats:
        html_path = reports_dir / f"report_{timestamp}.html"
        render_html(report, str(html_path))
        console.print(f"[green]HTML report saved to: {html_path}[/green]")

    if "md" in formats or "markdown" in formats:
        md_path = reports_dir / f"report_{timestamp}.md"
        save_markdown(score_cards, job, str(md_path))
        console.print(f"[green]Markdown report saved to: {md_path}[/green]")

    # Save JSON report
    store.save_report(report.model_dump(mode="json"))

    sm.transition(Stage.COMPLETE)
    console.print("[bold green]招聘流程完成![/bold green]")


if __name__ == "__main__":
    app()
