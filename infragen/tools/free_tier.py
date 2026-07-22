"""Deterministic free-tier guardrail.

Parses Terraform HCL with python-hcl2 and checks every resource block
against the rule set in config.py. No LLM involved — a dict lookup cannot
miss a paid instance type. The LLM agent layer only explains these findings.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

import hcl2

from infragen.config import AWS_FREE_TIER_RULES, GCP_FREE_TIER_RULES, FreeTierRule

_ALL_RULES: dict[str, FreeTierRule] = {
    rule.resource_type: rule for rule in (*AWS_FREE_TIER_RULES, *GCP_FREE_TIER_RULES)
}

Severity = str  # "violation" | "warning"


@dataclass
class Finding:
    severity: Severity
    resource_address: str       # e.g. 'aws_instance.web'
    message: str
    attribute: str | None = None
    actual_value: str | None = None
    suggestion: str | None = None

    def as_dict(self) -> dict:
        return {
            "severity": self.severity,
            "resource": self.resource_address,
            "message": self.message,
            "attribute": self.attribute,
            "actual_value": self.actual_value,
            "suggestion": self.suggestion,
        }


@dataclass
class AuditResult:
    findings: list[Finding] = field(default_factory=list)

    @property
    def violations(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "violation"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    @property
    def passed(self) -> bool:
        return not self.violations


def _clean(value: object) -> object:
    """Strip the literal quote characters python-hcl2 leaves on keys/strings."""
    if isinstance(value, str) and len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def _is_unresolved(value: object) -> bool:
    """True when the attribute value is an interpolation/reference we can't evaluate."""
    return isinstance(value, str) and ("${" in value or value.startswith("var."))


def _check_resource(resource_type: str, name: str, attrs: dict) -> Finding | None:
    rule = _ALL_RULES.get(resource_type)
    if rule is None:
        return None
    address = f"{resource_type}.{name}"

    if rule.attribute is None:
        # Resource type is never free — flag its mere presence.
        return Finding(
            severity="violation",
            resource_address=address,
            message=rule.note,
        )

    value = _clean(attrs.get(rule.attribute))
    if value is None or _is_unresolved(value):
        return Finding(
            severity="warning",
            resource_address=address,
            attribute=rule.attribute,
            actual_value=None if value is None else str(value),
            message=(
                f"Could not statically verify '{rule.attribute}' (missing or set via variable). "
                f"{rule.note}"
            ),
            suggestion=rule.suggestion,
        )

    if str(value) not in rule.allowed_values:
        return Finding(
            severity="violation",
            resource_address=address,
            attribute=rule.attribute,
            actual_value=str(value),
            message=f"'{value}' is not free tier eligible. {rule.note}",
            suggestion=rule.suggestion,
        )
    return None


class HclParseError(ValueError):
    """Raised when the input is not parseable HCL (e.g. an LLM refusal or prose)."""


def audit_hcl(hcl_text: str) -> AuditResult:
    """Audit a single Terraform file's contents."""
    try:
        parsed = hcl2.load(io.StringIO(hcl_text))
    except Exception as err:  # lark raises many exception types
        raise HclParseError(f"input is not valid HCL: {err}") from err
    result = AuditResult()
    for resource_block in parsed.get("resource", []):
        for resource_type, instances in resource_block.items():
            for name, attrs in instances.items():
                attrs = {k: v for k, v in (attrs or {}).items() if k != "__is_block__"}
                finding = _check_resource(str(_clean(resource_type)), str(_clean(name)), attrs)
                if finding:
                    result.findings.append(finding)
    return result


def audit_dir(directory: str | Path) -> AuditResult:
    """Audit every .tf file in a directory (non-recursive, like terraform)."""
    result = AuditResult()
    for tf_file in sorted(Path(directory).glob("*.tf")):
        file_result = audit_hcl(tf_file.read_text(encoding="utf-8"))
        result.findings.extend(file_result.findings)
    return result
