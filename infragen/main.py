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
    """Run terraform validate + tflint on a directory."""
    _not_yet("validate", 2)


@app.command()
def doctor() -> None:
    """Check that terraform / aws / gcloud are installed and authenticated."""
    _not_yet("doctor", 2)


if __name__ == "__main__":
    app()
