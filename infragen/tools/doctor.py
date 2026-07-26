"""Prerequisite checks: is terraform installed, are cloud CLIs authenticated,
is the Groq key present. Pure subprocess/env checks — no LLM."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str
    fix_hint: str = ""
    required: bool = True


def _run_quiet(args: list[str], timeout: int = 30) -> tuple[bool, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return proc.returncode == 0, (proc.stdout or proc.stderr).strip()
    except (subprocess.TimeoutExpired, OSError) as err:
        return False, str(err)


def check_terraform() -> CheckResult:
    exe = shutil.which("terraform")
    if not exe:
        return CheckResult(
            "terraform", False, "not found on PATH",
            "Install: https://developer.hashicorp.com/terraform/install",
        )
    ok, out = _run_quiet([exe, "version"])
    version = out.splitlines()[0] if out else "unknown version"
    return CheckResult("terraform", ok, version)


def check_groq_key() -> CheckResult:
    # Importing config loads the .env lookup chain (project, package, home) -
    # checking os.environ directly would false-negative when the key lives in
    # a .env file.
    from infragen import config

    try:
        config.get_groq_api_key()
        return CheckResult("groq api key", True, "GROQ_API_KEY is set")
    except config.MissingAPIKeyError:
        return CheckResult(
            "groq api key", False, "GROQ_API_KEY not set",
            "Free key at https://console.groq.com/keys - put it in .env",
        )


def check_aws() -> CheckResult:
    exe = shutil.which("aws")
    if not exe:
        return CheckResult(
            "aws cli", False, "not found on PATH",
            "Install: https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html",
            required=False,
        )
    ok, out = _run_quiet([exe, "sts", "get-caller-identity", "--output", "text", "--query", "Account"])
    if ok:
        return CheckResult("aws cli", True, f"authenticated (account {out})", required=False)
    return CheckResult(
        "aws cli", False, "installed but not authenticated",
        "Run: aws configure", required=False,
    )


def check_gcloud() -> CheckResult:
    exe = shutil.which("gcloud")
    if not exe:
        return CheckResult(
            "gcloud cli", False, "not found on PATH",
            "Install: https://cloud.google.com/sdk/docs/install",
            required=False,
        )
    ok, out = _run_quiet([exe, "auth", "list", "--filter=status:ACTIVE", "--format=value(account)"])
    if ok and out:
        return CheckResult("gcloud cli", True, f"authenticated ({out})", required=False)
    return CheckResult(
        "gcloud cli", False, "installed but not authenticated",
        "Run: gcloud auth login && gcloud auth application-default login", required=False,
    )


def check_tflint() -> CheckResult:
    if shutil.which("tflint"):
        return CheckResult("tflint", True, "installed (extra lint coverage)", required=False)
    return CheckResult(
        "tflint", False, "not installed (optional)",
        "Install: https://github.com/terraform-linters/tflint", required=False,
    )


def run_all() -> list[CheckResult]:
    checks = [check_terraform(), check_groq_key(), check_aws(), check_gcloud(), check_tflint()]
    return checks


def cloud_ready(checks: list[CheckResult]) -> bool:
    """True when at least one cloud CLI is authenticated."""
    by_name = {c.name: c for c in checks}
    return by_name["aws cli"].ok or by_name["gcloud cli"].ok
