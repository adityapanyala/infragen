"""Central configuration: API keys, model selection, and free tier limits.

Model IDs are never hardcoded in agents — they always come from here, and
tools/llm.py validates them against Groq's live /models endpoint at startup
because Groq rotates/deprecates models regularly.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

# Load the first .env found, in priority order (already-set vars always win):
# 1. the user's project: walk up from the current working directory
#    (find_dotenv's DEFAULT walks up from this source file instead, which only
#    works for editable installs - from PyPI, config.py lives in site-packages)
# 2. this package's repo root (dev convenience for editable installs)
# 3. a global ~/.infragen.env
load_dotenv(find_dotenv(usecwd=True))
load_dotenv()
load_dotenv(Path.home() / ".infragen.env")

GROQ_API_BASE = "https://api.groq.com/openai/v1"

# Preferred models, in order. tools/llm.py picks the first one that the
# live /models endpoint reports as available.
MODEL_MAIN_CANDIDATES = [
    os.getenv("INFRAGEN_MODEL_MAIN", "openai/gpt-oss-120b"),
    "openai/gpt-oss-20b",
    "llama-3.3-70b-versatile",
]
MODEL_FAST_CANDIDATES = [
    os.getenv("INFRAGEN_MODEL_FAST", "openai/gpt-oss-20b"),
    "llama-3.1-8b-instant",
    "openai/gpt-oss-120b",
]

# Directory (inside the *user's* project) where all generated artifacts live.
WORKSPACE_DIR = ".infragen"


def get_groq_api_key() -> str:
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise MissingAPIKeyError(
            "GROQ_API_KEY is not set. Get a free key at https://console.groq.com/keys "
            "and put it in a .env file (see .env.example) or export it."
        )
    return key


class MissingAPIKeyError(RuntimeError):
    pass


@dataclass(frozen=True)
class FreeTierRule:
    """A single free-tier constraint for one resource type."""

    resource_type: str          # e.g. "aws_instance"
    attribute: str | None       # attribute to check, e.g. "instance_type"; None = always flagged
    allowed_values: tuple[str, ...] = ()  # allowed attribute values; empty + attribute=None → always violation
    note: str = ""              # human explanation / limit description
    suggestion: str | None = None  # free-tier substitute value, if any


# The deterministic guardrail in tools/free_tier.py checks generated HCL
# against these rules. Keep entries factual; the LLM only *explains* hits.
AWS_FREE_TIER_RULES: list[FreeTierRule] = [
    FreeTierRule(
        resource_type="aws_instance",
        attribute="instance_type",
        allowed_values=("t2.micro", "t3.micro", "t3a.micro", "t4g.micro"),
        note="Free tier EC2 eligibility is account-specific since the 2025 plan change; "
             "micro burstable types are the safe set. infragen queries the live eligible "
             "list at deploy time (tools/aws_info.py).",
        suggestion="t3.micro",
    ),
    FreeTierRule(
        resource_type="aws_db_instance",
        attribute="instance_class",
        allowed_values=("db.t2.micro", "db.t3.micro", "db.t4g.micro"),
        note="RDS free tier covers 750 hrs/month of db.t2.micro/db.t3.micro/db.t4g.micro.",
        suggestion="db.t3.micro",
    ),
    FreeTierRule(
        resource_type="aws_nat_gateway",
        attribute=None,
        note="NAT gateways are NEVER free (~$32/month + data). Use public subnets or instance NAT.",
    ),
    FreeTierRule(
        resource_type="aws_eip",
        attribute=None,
        note="Elastic IPs incur hourly charges since Feb 2024. Avoid unless strictly required.",
    ),
    FreeTierRule(
        resource_type="aws_ebs_volume",
        attribute="type",
        allowed_values=("gp2", "gp3", "standard"),
        note="Free tier covers 30GB of gp2/gp3/standard EBS. Provisioned-IOPS types (io1/io2) are never free.",
        suggestion="gp3",
    ),
]

GCP_FREE_TIER_RULES: list[FreeTierRule] = [
    FreeTierRule(
        resource_type="google_compute_instance",
        attribute="machine_type",
        allowed_values=("e2-micro", "f1-micro"),
        note="GCP always-free covers 1 e2-micro instance per month in us-west1/us-central1/us-east1.",
        suggestion="e2-micro",
    ),
    FreeTierRule(
        resource_type="google_sql_database_instance",
        attribute=None,
        note="Cloud SQL has NO free tier. Use Firestore (1GB free) or run the DB on the free e2-micro.",
    ),
]

# Informational limits used by the Review Agent / Explainer for usage warnings
# (these are quota notes, not per-resource block rules).
FREE_TIER_QUOTAS = {
    "aws": {
        "s3": "5 GB standard storage, 20k GET / 2k PUT per month (first 12 months)",
        "lambda": "1M requests + 400k GB-seconds per month (always free)",
        "dynamodb": "25 GB storage, 25 RCU / 25 WCU (always free)",
        "cloudfront": "1 TB data transfer out per month (always free)",
        "ec2": "750 hrs/month t2.micro or t3.micro (first 12 months)",
        "rds": "750 hrs/month db.t2/t3/t4g.micro + 20 GB storage (first 12 months)",
    },
    "gcp": {
        "compute": "1 e2-micro/month in us-west1, us-central1, or us-east1 (always free)",
        "storage": "5 GB regional storage in US regions (always free)",
        "cloud_functions": "2M invocations per month (always free)",
        "cloud_run": "2M requests + 360k GB-seconds per month (always free)",
        "firestore": "1 GB storage, 50k reads / 20k writes per day (always free)",
    },
}
