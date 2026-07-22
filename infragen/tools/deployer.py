"""Cross-platform deployment step executor.

Runs the planner's Step list via subprocess with output streamed to the
console. Python instead of a generated deploy.sh so it works identically
on Windows / macOS / Linux.
"""

from __future__ import annotations

import subprocess

from rich.console import Console

from infragen.agents.deployment_planner import Step


class StepFailedError(RuntimeError):
    def __init__(self, step: Step, returncode: int):
        super().__init__(f"step failed (exit {returncode}): {step.description}")
        self.step = step
        self.returncode = returncode


def execute(steps: list[Step], console: Console) -> None:
    """Run all steps in order; raises StepFailedError on the first failure."""
    for index, step in enumerate(steps, 1):
        console.print(f"[bold cyan]step {index}/{len(steps)}[/bold cyan] {step.description}")
        command = " ".join(step.argv) if step.shell else step.argv
        proc = subprocess.Popen(
            command,
            cwd=step.cwd,
            shell=step.shell,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            console.print(f"[dim]  {line.rstrip()}[/dim]")
        proc.wait()
        if proc.returncode != 0:
            raise StepFailedError(step, proc.returncode)
        console.print(f"[green]  done[/green]")
