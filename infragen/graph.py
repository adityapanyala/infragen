"""The LangGraph StateGraph that drives infragen's generate workflow.

Phase 3 scope: tf_write -> guardrail -> validate, with a rewrite loop
(validation errors or guardrail violations send the state back to the
writer, max 3 attempts). Deploy nodes (plan/review/apply) attach in Phase 4.
"""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, StateGraph

MAX_ATTEMPTS = 3


class InfraGenState(TypedDict, total=False):
    request: str                 # user's natural-language ask
    provider: str                # "aws" | "gcp"
    workdir: str                 # the .infragen directory (absolute path)
    app_spec: dict | None        # scanner output (used from Phase 4)

    hcl: str                     # latest generated Terraform
    attempts: int                # tf_write invocations so far
    feedback: list[str]          # errors fed back into the next rewrite
    guardrail_findings: list[dict]
    validate_ok: bool
    log: Annotated[list[str], operator.add]  # progress lines for the UI


def _route_after_guardrail(state: InfraGenState) -> str:
    violations = [f for f in state.get("guardrail_findings", []) if f["severity"] == "violation"]
    if violations and state.get("attempts", 0) < MAX_ATTEMPTS:
        return "tf_write"
    return "validate"


def _route_after_validate(state: InfraGenState) -> str:
    if not state.get("validate_ok") and state.get("attempts", 0) < MAX_ATTEMPTS:
        return "tf_write"
    return END


def build_generate_graph():
    """Compile the generate workflow graph."""
    # Imports are local so importing graph.py never needs an API key.
    from infragen.agents.tf_writer import tf_write_node
    from infragen.agents.free_tier_guard import guardrail_node
    from infragen.agents.validator import validate_node

    graph = StateGraph(InfraGenState)
    graph.add_node("tf_write", tf_write_node)
    graph.add_node("guardrail", guardrail_node)
    graph.add_node("validate", validate_node)

    graph.set_entry_point("tf_write")
    graph.add_edge("tf_write", "guardrail")
    graph.add_conditional_edges("guardrail", _route_after_guardrail, ["tf_write", "validate"])
    graph.add_conditional_edges("validate", _route_after_validate, ["tf_write", END])
    return graph.compile()
