"""Rich-powered interactive REPL: describe infrastructure, get audited HCL."""

from __future__ import annotations

from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.syntax import Syntax

from infragen import __version__

console = Console()

_WELCOME = """[bold]InfraGen[/bold] - describe infrastructure in plain English, get free-tier Terraform.

Examples:
  create an S3 bucket with versioning for my app assets
  a t2.micro EC2 instance running ubuntu with port 8000 open
  a GCP cloud function that handles webhook posts

Commands: [cyan]help[/cyan]  [cyan]exit[/cyan]"""


def _show_result(state: dict) -> None:
    for line in state.get("log", []):
        console.print(f"[dim]{line}[/dim]")

    violations = [f for f in state.get("guardrail_findings", []) if f["severity"] == "violation"]
    warnings = [f for f in state.get("guardrail_findings", []) if f["severity"] == "warning"]

    if state.get("hcl"):
        console.print(Panel(
            Syntax(state["hcl"], "terraform", line_numbers=False, word_wrap=True),
            title="generated Terraform",
            border_style="green" if state.get("validate_ok") and not violations else "red",
        ))

    if state.get("validate_ok") and not violations:
        console.print("[green]PASS[/green] terraform validate + free-tier audit")
        console.print(f"Saved to [cyan]{Path(state['workdir']) / 'main.tf'}[/cyan]")
    else:
        if violations:
            console.print("[red]Free-tier violations remain after max rewrite attempts:[/red]")
            for v in violations:
                console.print(f"  [red]FAIL[/red] {v['resource']}: {v['message']}")
        if not state.get("validate_ok"):
            console.print("[red]terraform validate still failing after max attempts:[/red]")
            for e in state.get("feedback", []):
                console.print(f"  [red]{e}[/red]")

    for w in warnings:
        console.print(f"[yellow]WARN[/yellow] {w['resource']}: {w['message']}")


def run(project_root: str = ".") -> None:
    from infragen.agents.orchestrator import run_generate

    console.print(Panel(_WELCOME, title=f"infragen {__version__}", border_style="green"))

    while True:
        try:
            request = Prompt.ask("\n[bold green]infragen[/bold green]").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\nbye")
            return

        if not request:
            continue
        if request.lower() in {"exit", "quit", "q"}:
            console.print("bye")
            return
        if request.lower() == "help":
            console.print(Panel(_WELCOME, border_style="dim"))
            continue

        with console.status("[dim]agents working...[/dim]"):
            try:
                state = run_generate(request, project_root)
            except Exception as err:  # surface agent/API errors without killing the REPL
                console.print(f"[red]error:[/red] {err}")
                continue
        _show_result(state)
