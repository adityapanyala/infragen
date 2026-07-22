"""Multi-Cloud Translator agent — converts Terraform between AWS and GCP,
then runs the result through the deterministic free-tier guardrail."""

from __future__ import annotations

from dataclasses import dataclass

from langchain_core.messages import HumanMessage, SystemMessage

from infragen.agents.explainer import read_tf
from infragen.agents.tf_writer import _constraints_text, _strip_fences
from infragen.tools import free_tier
from infragen.tools.llm import get_llm

_SYSTEM_PROMPT = """You translate Terraform configurations between AWS and Google Cloud.
Translate the given configuration to {target_name}, preserving the architecture's
intent (same components, same connectivity, same behavior).

Resource mapping guidance:
- aws_s3_bucket (+website config) <-> google_storage_bucket (+website block)
- aws_instance <-> google_compute_instance
- aws_lambda_function <-> google_cloudfunctions2_function
- aws_dynamodb_table <-> google_firestore_database
- aws_security_group <-> google_compute_firewall
- IAM: translate to the target cloud's idiom, least privilege

Free tier constraints for the target (the result MUST satisfy these):
{constraints}

Rules:
- Output ONLY raw HCL for the target cloud. No markdown fences, no commentary.
- Include terraform block with required_providers and provider block \
(region us-east-1 for AWS, us-central1 for GCP).
- If a resource has no direct equivalent, use the closest free-tier service and \
add an HCL comment explaining the substitution."""


@dataclass
class TranslationResult:
    hcl: str
    audit: free_tier.AuditResult


def translate(path: str, target: str) -> TranslationResult:
    """Translate the Terraform at `path` to the `target` cloud ("aws"|"gcp")."""
    source_hcl = read_tf(path)
    response = get_llm().invoke([
        SystemMessage(content=_SYSTEM_PROMPT.format(
            target_name="Google Cloud" if target == "gcp" else "AWS",
            constraints=_constraints_text(target),
        )),
        HumanMessage(content=source_hcl),
    ])
    hcl = _strip_fences(response.content)
    try:
        audit = free_tier.audit_hcl(hcl)
    except free_tier.HclParseError:
        audit = free_tier.AuditResult(findings=[free_tier.Finding(
            severity="violation",
            resource_address="(output)",
            message="translated output was not valid HCL - re-run the translation",
        )])
    return TranslationResult(hcl=hcl, audit=audit)
