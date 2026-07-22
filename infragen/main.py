"""Typer entry point for the infragen CLI.

Commands fill in over the phases; anything not yet implemented says so
instead of crashing.
"""

from __future__ import annotations

import sys

import typer
from rich.console import Console

from infragen import __version__

# Legacy Windows consoles use cp1252; LLM output can contain any Unicode.
# Replace unencodable characters instead of crashing the whole command.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(errors="replace")
        except (ValueError, OSError):
            pass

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
        from infragen import repl

        repl.run()


@app.command()
def deploy(
    dry_run: bool = typer.Option(False, "--dry-run", help="Generate everything, apply nothing"),
    provider: str = typer.Option("aws", "--provider", help="Target cloud: aws or gcp"),
    regenerate: bool = typer.Option(False, "--regenerate", help="Regenerate Terraform even if .infragen/main.tf exists"),
    path: str = typer.Argument(".", help="Project root to scan and deploy"),
) -> None:
    """Scan the current project, generate Terraform, review, and deploy."""
    from pathlib import Path

    from infragen.agents import deployment_planner, review
    from infragen.agents.orchestrator import run_generate, workspace_dir
    from infragen.agents.project_scanner import describe_for_writer, scan_project
    from infragen.tools import deployer, free_tier, terraform

    if provider not in {"aws", "gcp"}:
        console.print("[red]--provider must be aws or gcp[/red]")
        raise typer.Exit(code=2)

    spec, notes = scan_project(path)
    for note in notes:
        console.print(f"[yellow]WARN[/yellow] {note}")
    if not spec.frontend and not spec.backend:
        console.print("[red]No deployable app detected (no frontend or Python backend found).[/red]")
        raise typer.Exit(code=1)

    detected = []
    if spec.frontend:
        detected.append(f"{spec.frontend.framework} frontend at {spec.frontend.path}")
    if spec.backend:
        detected.append(f"{spec.backend.framework} backend at {spec.backend.path}")
    console.print(f"detected: [cyan]{'; '.join(detected)}[/cyan]")

    workdir = workspace_dir(path)
    existing_tf = (workdir / "main.tf").is_file()

    if existing_tf and not regenerate:
        # Idempotent redeploy: reuse the Terraform that already manages this
        # stack. Regenerating would rename resources and churn the whole stack.
        console.print(f"reusing existing [cyan]{workdir / 'main.tf'}[/cyan] "
                      "(pass [cyan]--regenerate[/cyan] to generate fresh Terraform)")
    else:
        instance_type = "e2-micro"
        if provider == "aws" and spec.backend:
            from infragen.tools import aws_info

            with console.status("[dim]checking free-tier eligible instance types for this account...[/dim]"):
                instance_type = aws_info.preferred_instance_type()
            console.print(f"free-tier eligible instance type: [cyan]{instance_type}[/cyan]")

        request = describe_for_writer(spec, provider, instance_type=instance_type)
        with console.status("[dim]generating Terraform (agents working)...[/dim]"):
            state = run_generate(request, path, provider=provider, app_spec=spec.as_dict())
        for line in state.get("log", []):
            console.print(f"[dim]{line}[/dim]")

        violations = [f for f in state.get("guardrail_findings", []) if f["severity"] == "violation"]
        if not state.get("validate_ok") or violations:
            console.print("[red]Generation failed free-tier audit or terraform validate - aborting.[/red]")
            raise typer.Exit(code=1)
    with console.status("[dim]terraform plan...[/dim]"):
        init_result = terraform.init(workdir)
        if not init_result.ok:
            console.print(f"[red]terraform init failed:[/red]\n{init_result.output[-2000:]}")
            raise typer.Exit(code=1)
        plan_result = terraform.plan(workdir)
    if not plan_result.ok:
        console.print(f"[red]terraform plan failed:[/red]\n{plan_result.output[-2000:]}")
        raise typer.Exit(code=1)

    audit = free_tier.audit_dir(workdir)
    placeholder_outputs = {
        "frontend_bucket_name": "(created after apply)",
        "backend_public_ip": "(created after apply)",
        "backend_ssh_user": "ubuntu",
    }
    preview_steps = deployment_planner.build_steps(spec, provider, placeholder_outputs, workdir)
    review.render_review(console, terraform.summarize_plan(plan_result), audit, preview_steps)

    if dry_run:
        console.print(f"[cyan]--dry-run:[/cyan] nothing applied. Terraform saved in {workdir}")
        raise typer.Exit()

    if not typer.confirm("Deploy this?"):
        console.print("aborted - nothing was created")
        raise typer.Exit()

    console.print("[bold]terraform apply[/bold] (this can take a few minutes)")
    apply_result = terraform.apply(workdir)
    if not apply_result.ok:
        console.print(f"[red]terraform apply failed:[/red]\n{apply_result.output[-3000:]}")
        raise typer.Exit(code=1)
    console.print("[green]infrastructure created[/green]")

    outputs = terraform.outputs(workdir)
    try:
        steps = deployment_planner.build_steps(spec, provider, outputs, workdir)
    except deployment_planner.MissingOutputError as err:
        console.print(f"[red]{err}[/red]")
        console.print("Infrastructure is up but code deploy steps could not be built. "
                      "Run [cyan]infragen destroy[/cyan] to tear down, or deploy manually.")
        raise typer.Exit(code=1)
    deployment_planner.save_steps(steps, workdir)

    try:
        deployer.execute(steps, console)
    except deployer.StepFailedError as err:
        console.print(f"[red]{err}[/red]")
        console.print("Infrastructure is up; fix the issue and re-run [cyan]infragen deploy[/cyan] "
                      "(idempotent) or [cyan]infragen destroy[/cyan] to tear down.")
        raise typer.Exit(code=1)

    console.print("\n[bold green]deployment complete[/bold green]")
    for name, value in outputs.items():
        console.print(f"  {name} = [cyan]{value}[/cyan]")

    try:
        from infragen.agents import docs_generator

        readme_path = docs_generator.generate_readme(workdir, outputs)
        console.print(f"docs written to [cyan]{readme_path}[/cyan]")
    except Exception as err:  # docs are nice-to-have; never fail the deploy over them
        console.print(f"[yellow]WARN[/yellow] could not generate README: {err}")


@app.command()
def destroy(
    path: str = typer.Argument(".", help="Project root previously deployed with infragen"),
    yes: bool = typer.Option(False, "--yes", help="Skip the confirmation prompt"),
) -> None:
    """Tear down everything infragen deployed for this project (with confirmation)."""
    from infragen.agents.orchestrator import workspace_dir
    from infragen.tools import terraform

    workdir = workspace_dir(path)
    if not (workdir / "main.tf").is_file():
        console.print(f"[red]No infragen workspace found at {workdir}[/red]")
        raise typer.Exit(code=1)

    resources = terraform.state_list(workdir)
    if not resources:
        console.print("Nothing is deployed (state is empty).")
        raise typer.Exit()

    console.print("[bold]The following resources will be DESTROYED:[/bold]")
    for address in resources:
        console.print(f"  [red]{address}[/red]")
    if not yes and not typer.confirm("Destroy all of the above?"):
        console.print("aborted - nothing was destroyed")
        raise typer.Exit()

    console.print("[bold]terraform destroy[/bold] (this can take a few minutes)")
    result = terraform.destroy(workdir)
    if not result.ok:
        console.print(f"[red]terraform destroy failed:[/red]\n{result.output[-3000:]}")
        raise typer.Exit(code=1)
    console.print("[green]all resources destroyed - you will not be billed[/green]")


@app.command()
def explain(path: str = typer.Argument(..., help="Path to a .tf file or directory")) -> None:
    """Explain Terraform files in plain English."""
    from rich.markdown import Markdown

    from infragen.agents import explainer

    try:
        with console.status("[dim]reading and explaining...[/dim]"):
            summary = explainer.explain(path)
    except FileNotFoundError as err:
        console.print(f"[red]{err}[/red]")
        raise typer.Exit(code=1)
    console.print(Markdown(summary))


@app.command()
def translate(
    path: str = typer.Argument(..., help="Path to Terraform to translate"),
    to: str = typer.Option(..., "--to", help="Target cloud: aws or gcp"),
    output: str = typer.Option(None, "--output", "-o", help="Directory to write the translated main.tf"),
) -> None:
    """Translate Terraform between AWS and GCP (result is free-tier audited)."""
    from pathlib import Path

    from rich.panel import Panel
    from rich.syntax import Syntax

    from infragen.agents import translator

    if to not in {"aws", "gcp"}:
        console.print("[red]--to must be aws or gcp[/red]")
        raise typer.Exit(code=2)

    try:
        with console.status("[dim]translating...[/dim]"):
            result = translator.translate(path, to)
    except FileNotFoundError as err:
        console.print(f"[red]{err}[/red]")
        raise typer.Exit(code=1)

    console.print(Panel(
        Syntax(result.hcl, "terraform", word_wrap=True),
        title=f"translated to {to}",
        border_style="green" if result.audit.passed else "red",
    ))
    for finding in result.audit.violations:
        console.print(f"[red]FAIL[/red] {finding.resource_address}: {finding.message}")
    for finding in result.audit.warnings:
        console.print(f"[yellow]WARN[/yellow] {finding.resource_address}: {finding.message}")
    if result.audit.passed:
        console.print("[green]PASS[/green] free-tier audit")

    out_dir = Path(output) if output else Path(path).parent / f"translated-{to}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "main.tf"
    out_file.write_text(result.hcl, encoding="utf-8")
    console.print(f"saved to [cyan]{out_file}[/cyan]")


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
