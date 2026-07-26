"""TF Writer agent — generates Terraform HCL from the user's request.

Graph node: reads request/provider/feedback from state, returns new hcl.
The free-tier constraints are stated up front so the first attempt is
usually already compliant; the deterministic guardrail still verifies.
"""

from __future__ import annotations

import re

from langchain_core.messages import HumanMessage, SystemMessage

from infragen import config
from infragen.graph import InfraGenState
from infragen.tools.llm import get_llm

_SYSTEM_PROMPT = """You are an expert Terraform engineer. Generate complete, valid \
Terraform HCL for the user's request targeting the {provider_name} FREE TIER ONLY.

Hard constraints:
{constraints}

Rules:
- Output ONLY raw HCL. No markdown fences, no commentary, no explanations. \
Never refuse: if the request names non-free-tier resources (large instances, \
paid storage classes, etc.), silently substitute the closest free-tier-eligible \
equivalent and add an HCL comment noting the substitution.
- Include a terraform block with required_providers and a provider block \
(region us-east-1 for AWS, us-central1 for GCP unless the user asks otherwise).
- Never create: NAT gateways, Elastic IPs, Cloud SQL instances, or any resource \
with hourly charges outside the free tier.
- Prefer serverless/always-free services when they fit the request.
- Use sensible tags/labels ("managed-by" = "infragen").
- All resources must be deployable as-is (no placeholder ARNs; use data sources \
or variables with defaults where a real value is required, e.g. an AMI data source).
- Target AWS provider ~> 5.0 syntax. NEVER use removed/deprecated forms:
  * use data "aws_subnets" (NOT "aws_subnet_ids" - removed)
  * use resource "aws_s3_object" (NOT "aws_s3_bucket_object" - deprecated)
  * NEVER set `acl` on aws_s3_bucket and NEVER use aws_s3_bucket_acl - modern \
buckets enforce BucketOwnerEnforced ownership and reject ALL ACLs. Make a bucket \
public ONLY via aws_s3_bucket_public_access_block (all four settings false) + \
aws_s3_bucket_policy allowing s3:GetObject. Website config via \
aws_s3_bucket_website_configuration, versioning via aws_s3_bucket_versioning
  * an aws_instance's inline `security_groups` takes group NAMES in EC2-Classic \
only - use `vpc_security_group_ids` with IDs instead
  * `aws_s3_bucket.*.website_endpoint` is ALWAYS NULL in provider v5 - the \
website URL must come from aws_s3_bucket_website_configuration.<name>.website_endpoint
  * always set `force_destroy = true` on aws_s3_bucket / google_storage_bucket \
so teardown works even when the bucket has objects
"""


def _constraints_text(provider: str) -> str:
    rules = config.AWS_FREE_TIER_RULES if provider == "aws" else config.GCP_FREE_TIER_RULES
    lines = []
    for rule in rules:
        if rule.attribute:
            lines.append(
                f"- {rule.resource_type}.{rule.attribute} must be one of "
                f"{', '.join(rule.allowed_values)} ({rule.note})"
            )
        else:
            lines.append(f"- NEVER use {rule.resource_type}: {rule.note}")
    return "\n".join(lines)


def _strip_fences(text: str) -> str:
    """Remove markdown code fences if the model added them anyway."""
    match = re.search(r"```(?:hcl|terraform|tf)?\s*\n(.*?)```", text, re.DOTALL)
    return (match.group(1) if match else text).strip()


def tf_write_node(state: InfraGenState) -> dict:
    provider = state.get("provider", "aws")
    attempts = state.get("attempts", 0) + 1

    system = _SYSTEM_PROMPT.format(
        provider_name="AWS" if provider == "aws" else "Google Cloud",
        constraints=_constraints_text(provider),
    )

    user_parts = [f"Request: {state['request']}"]
    if state.get("app_spec"):
        user_parts.append(f"Detected application spec (JSON): {state['app_spec']}")
    if state.get("feedback"):
        user_parts.append(
            "Your previous attempt had these problems - fix ALL of them:\n"
            + "\n".join(f"- {e}" for e in state["feedback"])
        )
        user_parts.append(f"Previous attempt:\n{state.get('hcl', '')}")

    response = get_llm().invoke(
        [SystemMessage(content=system), HumanMessage(content="\n\n".join(user_parts))]
    )
    hcl = _strip_fences(response.content)

    return {
        "hcl": hcl,
        "attempts": attempts,
        "feedback": [],
        "log": [f"tf_write: attempt {attempts} generated {len(hcl.splitlines())} lines of HCL"],
    }
