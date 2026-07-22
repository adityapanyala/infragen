"""Tests for graph routing and orchestrator helpers (no LLM calls)."""

from langgraph.graph import END

from infragen.agents.orchestrator import detect_provider
from infragen.graph import _route_after_guardrail, _route_after_validate


def _violation():
    return {"severity": "violation", "resource": "aws_instance.web", "message": "x"}


def test_guardrail_violation_loops_back_to_writer():
    state = {"guardrail_findings": [_violation()], "attempts": 1}
    assert _route_after_guardrail(state) == "tf_write"


def test_guardrail_pass_proceeds_to_validate():
    state = {"guardrail_findings": [], "attempts": 1}
    assert _route_after_guardrail(state) == "validate"


def test_guardrail_gives_up_after_max_attempts():
    state = {"guardrail_findings": [_violation()], "attempts": 3}
    assert _route_after_guardrail(state) == "validate"


def test_validate_failure_loops_back():
    assert _route_after_validate({"validate_ok": False, "attempts": 2}) == "tf_write"


def test_validate_success_ends():
    assert _route_after_validate({"validate_ok": True, "attempts": 1}) == END


def test_validate_gives_up_after_max_attempts():
    assert _route_after_validate({"validate_ok": False, "attempts": 3}) == END


def test_provider_detection():
    assert detect_provider("an S3 bucket for assets") == "aws"
    assert detect_provider("a GCP cloud function") == "gcp"
    assert detect_provider("deploy to Google cloud run") == "gcp"
    assert detect_provider("simple ec2 with nginx") == "aws"
