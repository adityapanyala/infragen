"""Orchestrator — the entry point the REPL talks to.

Phase 3 scope: detect the target provider, prepare the workspace, and run
the generate graph. Intent routing to explain/translate/deploy expands in
Phases 4-5.
"""

from __future__ import annotations

import re
from pathlib import Path

from infragen import config
from infragen.graph import InfraGenState, build_generate_graph

_GCP_HINTS = re.compile(r"\b(gcp|google|gcloud|firestore|cloud run|cloud function)\b", re.IGNORECASE)


def detect_provider(request: str) -> str:
    return "gcp" if _GCP_HINTS.search(request) else "aws"


def workspace_dir(project_root: str | Path = ".") -> Path:
    return (Path(project_root) / config.WORKSPACE_DIR).resolve()


def run_generate(
    request: str,
    project_root: str | Path = ".",
    *,
    provider: str | None = None,
    app_spec: dict | None = None,
) -> InfraGenState:
    """Run the tf_write -> guardrail -> validate loop; returns final state."""
    graph = build_generate_graph()
    initial: InfraGenState = {
        "request": request,
        "provider": provider or detect_provider(request),
        "workdir": str(workspace_dir(project_root)),
        "app_spec": app_spec,
        "attempts": 0,
        "feedback": [],
        "log": [],
    }
    return graph.invoke(initial)
