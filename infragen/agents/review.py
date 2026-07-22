"""Review gate — the panel shown before anything is applied or destroyed.

Backed by the REAL `terraform plan` output (never an LLM summary of intent),
plus the deterministic guardrail findings and the literal deploy steps.
"""

from __future__ import annotations

from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table

from infragen.agents.deployment_planner import Step
from infragen.tools.free_tier import AuditResult
from infragen.tools.terraform import PlanSummary


def render_review(
    console: Console,
    plan_summary: PlanSummary,
    audit: AuditResult,
    steps: list[Step],
) -> None:
    resources = Table(show_header=False, box=None, pad_edge=False)
    for line in plan_summary.resources or ["(no resource list parsed - see terraform output above)"]:
        resources.add_row(f"  {line}")

    if audit.passed and not audit.warnings:
        tier_line = "[green]all resources within free tier limits[/green]"
    elif audit.passed:
        tier_line = f"[yellow]{len(audit.warnings)} warning(s) - review below[/yellow]"
    else:
        tier_line = f"[red]{len(audit.violations)} free-tier VIOLATION(S)[/red]"

    step_lines = Table(show_header=False, box=None, pad_edge=False)
    if steps:
        for i, step in enumerate(steps, 1):
            step_lines.add_row(f"  {i}. {step.description}")
    else:
        step_lines.add_row("  (infrastructure only - no code deployment steps)")

    body = Group(
        f"[bold]terraform plan:[/bold] {plan_summary.to_add} to add, "
        f"{plan_summary.to_change} to change, {plan_summary.to_destroy} to destroy",
        resources,
        f"[bold]free tier:[/bold] {tier_line}",
        "[bold]deploy steps:[/bold]",
        step_lines,
        "[bold]estimated monthly cost:[/bold] $0.00 (free tier)" if audit.passed
        else "[bold red]estimated monthly cost: NOT $0 - violations above[/bold red]",
    )
    console.print(Panel(body, title="review before deploy", border_style="yellow"))

    for finding in audit.violations:
        console.print(f"[red]FAIL[/red] {finding.resource_address}: {finding.message}")
    for finding in audit.warnings:
        console.print(f"[yellow]WARN[/yellow] {finding.resource_address}: {finding.message}")
