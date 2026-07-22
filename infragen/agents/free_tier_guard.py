"""Free Tier Guardrail graph node.

The audit itself is deterministic (tools/free_tier.py). This node runs it
and, when there are violations, turns them into rewrite feedback for the
TF Writer. No LLM call is needed for the loop — findings already carry
the substitute value.
"""

from __future__ import annotations

from infragen.graph import InfraGenState
from infragen.tools import free_tier


def guardrail_node(state: InfraGenState) -> dict:
    try:
        result = free_tier.audit_hcl(state["hcl"])
    except free_tier.HclParseError:
        # The writer produced prose (e.g. a refusal) instead of HCL — loop back.
        return {
            "guardrail_findings": [{
                "severity": "violation",
                "resource": "(output)",
                "message": "previous output was not valid Terraform HCL",
                "attribute": None, "actual_value": None, "suggestion": None,
            }],
            "feedback": [
                "Your output was not valid Terraform HCL. Output ONLY raw HCL code. "
                "If the request asks for non-free-tier resources, generate the closest "
                "free-tier-eligible equivalent instead of refusing or explaining."
            ],
            "log": ["guardrail: output was not parseable HCL"],
        }
    findings = [f.as_dict() for f in result.findings]

    feedback = []
    for finding in result.violations:
        line = f"{finding.resource_address}: {finding.message}"
        if finding.suggestion and finding.attribute:
            line += f" Set {finding.attribute} = \"{finding.suggestion}\"."
        elif finding.suggestion:
            line += f" Use {finding.suggestion} instead."
        else:
            line += " Remove this resource and restructure without it."
        feedback.append(line)

    status = "PASS" if result.passed else f"{len(result.violations)} violation(s)"
    return {
        "guardrail_findings": findings,
        "feedback": feedback,
        "log": [f"guardrail: {status}, {len(result.warnings)} warning(s)"],
    }
