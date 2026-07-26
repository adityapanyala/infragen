"""Subprocess wrappers around the terraform CLI (and optional tflint).

Every function returns a TerraformResult instead of raising on non-zero
exit, because failures (validation errors, plan diffs) are normal data
for the agent loop, not exceptions.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class TerraformResult:
    ok: bool
    command: str
    stdout: str
    stderr: str
    errors: list[str] = field(default_factory=list)  # structured messages when available

    @property
    def output(self) -> str:
        return (self.stdout + "\n" + self.stderr).strip()


class TerraformNotInstalledError(RuntimeError):
    pass


def terraform_path() -> str | None:
    return shutil.which("terraform")


def tflint_path() -> str | None:
    return shutil.which("tflint")


def _run(args: list[str], cwd: str | Path, timeout: int = 600) -> TerraformResult:
    exe = terraform_path()
    if exe is None:
        raise TerraformNotInstalledError(
            "terraform is not on PATH. Install it: https://developer.hashicorp.com/terraform/install"
        )
    proc = subprocess.run(
        [exe, *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return TerraformResult(
        ok=proc.returncode == 0,
        command="terraform " + " ".join(args),
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


def init(cwd: str | Path) -> TerraformResult:
    return _run(["init", "-no-color", "-input=false"], cwd)


def validate(cwd: str | Path) -> TerraformResult:
    """terraform validate with JSON output parsed into structured errors."""
    result = _run(["validate", "-no-color", "-json"], cwd)
    try:
        data = json.loads(result.stdout)
        result.errors = [
            d.get("summary", "") + (": " + d["detail"] if d.get("detail") else "")
            for d in data.get("diagnostics", [])
            if d.get("severity") == "error"
        ]
        result.ok = bool(data.get("valid", False))
    except json.JSONDecodeError:
        # validate can fail before producing JSON (e.g. init required)
        if not result.ok:
            result.errors = [result.output]
    return result


def plan(cwd: str | Path) -> TerraformResult:
    return _run(["plan", "-no-color", "-input=false", "-out=tfplan"], cwd)


@dataclass
class PlanSummary:
    to_add: int = 0
    to_change: int = 0
    to_destroy: int = 0
    resources: list[str] = field(default_factory=list)  # e.g. ["aws_instance.web (create)"]


def summarize_plan(plan_result: TerraformResult) -> PlanSummary:
    """Extract the resource diff from `terraform plan` text output."""
    summary = PlanSummary()
    match = re.search(
        r"Plan:\s*(\d+) to add,\s*(\d+) to change,\s*(\d+) to destroy",
        plan_result.stdout,
    )
    if match:
        summary.to_add, summary.to_change, summary.to_destroy = (
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3)),
        )
    for m in re.finditer(r"^\s*# ([\w.\[\]\"-]+) will be (created|updated in-place|destroyed|replaced)",
                         plan_result.stdout, re.MULTILINE):
        summary.resources.append(f"{m.group(1)} ({m.group(2)})")
    return summary


def apply(cwd: str | Path) -> TerraformResult:
    """Apply the saved plan file produced by plan()."""
    return _run(["apply", "-no-color", "-input=false", "tfplan"], cwd, timeout=1800)


def destroy(cwd: str | Path) -> TerraformResult:
    return _run(["destroy", "-no-color", "-input=false", "-auto-approve"], cwd, timeout=1800)


def outputs(cwd: str | Path) -> dict[str, str]:
    """Return terraform outputs as a simple {name: value} dict."""
    result = _run(["output", "-no-color", "-json"], cwd)
    if not result.ok:
        return {}
    try:
        raw = json.loads(result.stdout)
        return {k: str(v.get("value", "")) for k, v in raw.items()}
    except json.JSONDecodeError:
        return {}


def state_show(cwd: str | Path, address: str) -> str:
    """The rendered attributes of one resource in state ("" when absent)."""
    result = _run(["state", "show", "-no-color", address], cwd)
    return result.stdout if result.ok else ""


def state_list(cwd: str | Path) -> list[str]:
    """Resource addresses currently tracked in state (empty when no state)."""
    result = _run(["state", "list", "-no-color"], cwd)
    if not result.ok:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def tflint(cwd: str | Path) -> TerraformResult | None:
    """Run tflint if installed; None when unavailable (it's optional)."""
    exe = tflint_path()
    if exe is None:
        return None
    proc = subprocess.run(
        [exe, "--format=compact", "--no-color"],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=300,
    )
    result = TerraformResult(
        ok=proc.returncode == 0,
        command="tflint",
        stdout=proc.stdout,
        stderr=proc.stderr,
    )
    if not result.ok:
        result.errors = [line for line in proc.stdout.splitlines() if line.strip()]
    return result
