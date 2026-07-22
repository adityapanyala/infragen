"""Validator graph node.

Persists the generated HCL into the workspace, runs terraform init (once)
and terraform validate, and converts errors into rewrite feedback.
Deterministic — no LLM call.
"""

from __future__ import annotations

from pathlib import Path

from infragen.graph import InfraGenState
from infragen.tools import terraform


def validate_node(state: InfraGenState) -> dict:
    workdir = Path(state["workdir"])
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "main.tf").write_text(state["hcl"], encoding="utf-8")

    # Always init: each rewrite can introduce new providers (idempotent, fast
    # when the plugin cache is warm).
    init_result = terraform.init(workdir)
    if not init_result.ok:
        return {
            "validate_ok": False,
            "feedback": [f"terraform init failed: {init_result.output[-2000:]}"],
            "log": ["validate: terraform init failed"],
        }

    result = terraform.validate(workdir)
    if result.ok:
        return {"validate_ok": True, "feedback": [], "log": ["validate: PASS"]}

    errors = result.errors or [result.output[-2000:]]
    return {
        "validate_ok": False,
        "feedback": [f"terraform validate error: {e}" for e in errors],
        "log": [f"validate: {len(errors)} error(s)"],
    }
