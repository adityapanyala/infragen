"""Typer entry point for the infragen CLI.

Commands fill in over the phases; anything not yet implemented says so
instead of crashing.
"""

from __future__ import annotations

import typer
from rich.console import Console
from rich.panel import Panel

from infragen import __version__

app = typer.Typer(
    name="infragen",
    help="Multi-agent CLI that generates Terraform and deploys full-stack apps to AWS/GCP free tier.",
    no_args_is_help=False,
    invoke_without_command=True,
)
console = Console()


@app.callback()
def _main(ctx: typer.Context, version: bool = typer.Option(False, "--version", help="Show version")) -> None:
    if version:
        console.print(f"infragen {__version__}")
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        console.print(
            Panel(
                "[bold]InfraGen[/bold] — describe your app, deploy it to AWS/GCP free tier.\n\n"
                "The interactive REPL arrives in Phase 3. For now, try [cyan]infragen --help[/cyan].",
                title=f"infragen {__version__}",
                border_style="green",
            )
        )


def _not_yet(feature: str, phase: int) -> None:
    console.print(f"[yellow]{feature} is coming in Phase {phase} — not implemented yet.[/yellow]")
    raise typer.Exit(code=1)


@app.command()
def deploy(dry_run: bool = typer.Option(False, "--dry-run", help="Generate everything, apply nothing")) -> None:
    """Scan the current project, generate Terraform, review, and deploy."""
    _not_yet("deploy", 4)


@app.command()
def destroy() -> None:
    """Tear down everything infragen deployed for this project (with confirmation)."""
    _not_yet("destroy", 4)


@app.command()
def explain(path: str = typer.Argument(..., help="Path to a .tf file or directory")) -> None:
    """Explain Terraform files in plain English."""
    _not_yet("explain", 5)


@app.command()
def translate(
    path: str = typer.Argument(..., help="Path to Terraform to translate"),
    to: str = typer.Option(..., "--to", help="Target cloud: aws or gcp"),
) -> None:
    """Translate Terraform between AWS and GCP."""
    _not_yet("translate", 5)


@app.command()
def validate(path: str = typer.Argument(".", help="Directory containing Terraform")) -> None:
    """Run terraform validate + free-tier audit + tflint on a directory."""
    from infragen.tools import free_tier, terraform

    exit_code = 0

    tf_result = terraform.validate(path)
    if tf_result.ok:
        console.print("[green]PASS[/green] terraform validate")
    else:
        exit_code = 1
        console.print("[red]FAIL[/red] terraform validate:")
        for error in tf_result.errors or [tf_result.output]:
            console.print(f"    [red]{error}[/red]")

    audit = free_tier.audit_dir(path)
    if audit.passed and not audit.warnings:
        console.print("[green]PASS[/green] free-tier audit")
    for finding in audit.violations:
        exit_code = 1
        suffix = f" -> use [cyan]{finding.suggestion}[/cyan]" if finding.suggestion else ""
        console.print(f"[red]FAIL[/red] {finding.resource_address}: {finding.message}{suffix}")
    for finding in audit.warnings:
        console.print(f"[yellow]WARN[/yellow] {finding.resource_address}: {finding.message}")

    lint = terraform.tflint(path)
    if lint is None:
        console.print("[dim]tflint not installed - skipped (optional)[/dim]")
    elif lint.ok:
        console.print("[green]PASS[/green] tflint")
    else:
        console.print("[yellow]WARN[/yellow] tflint findings:")
        for error in lint.errors:
            console.print(f"    [yellow]{error}[/yellow]")

    raise typer.Exit(code=exit_code)


@app.command()
def doctor() -> None:
    """Check that terraform / aws / gcloud are installed and authenticated."""
    from rich.table import Table

    from infragen.tools import doctor as doctor_tool

    checks = doctor_tool.run_all()
    table = Table(title="infragen doctor", show_lines=False)
    table.add_column("check")
    table.add_column("status")
    table.add_column("detail")

    for check in checks:
        status = "[green]OK[/green]" if check.ok else (
            "[red]MISSING[/red]" if check.required else "[yellow]optional[/yellow]"
        )
        detail = check.detail if check.ok else f"{check.detail}\n[dim]{check.fix_hint}[/dim]"
        table.add_row(check.name, status, detail)
    console.print(table)

    required_ok = all(c.ok for c in checks if c.required)
    if not doctor_tool.cloud_ready(checks):
        console.print("[yellow]No cloud CLI is authenticated — deploys will fail until aws or gcloud is set up.[/yellow]")
    raise typer.Exit(code=0 if required_ok else 1)


if __name__ == "__main__":
    app()
