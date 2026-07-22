"""Account-specific AWS facts queried via the aws CLI.

AWS free tier eligibility is no longer uniform: accounts created after
mid-2025 are on the credit-based free plan where only certain instance
types are eligible (and it varies). Asking EC2 directly is the only
reliable answer.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from functools import lru_cache

# Used when the aws CLI is unavailable or the query fails.
FALLBACK_TYPES = ["t3.micro", "t2.micro", "t4g.micro"]

# Preference order among eligible types (x86 first: our AMIs default to x86).
_PREFERENCE = ["t3.micro", "t2.micro", "t3a.micro", "t4g.micro"]


@lru_cache(maxsize=1)
def free_tier_instance_types() -> list[str]:
    """Instance types this account can run free-tier, per the EC2 API."""
    exe = shutil.which("aws")
    if exe is None:
        return FALLBACK_TYPES
    try:
        proc = subprocess.run(
            [exe, "ec2", "describe-instance-types",
             "--filters", "Name=free-tier-eligible,Values=true",
             "--query", "InstanceTypes[].InstanceType", "--output", "json"],
            capture_output=True, text=True, timeout=60,
        )
        if proc.returncode != 0:
            return FALLBACK_TYPES
        types = json.loads(proc.stdout)
        return types if types else FALLBACK_TYPES
    except (subprocess.TimeoutExpired, OSError, json.JSONDecodeError):
        return FALLBACK_TYPES


def preferred_instance_type() -> str:
    """The best free-tier-eligible instance type for this account."""
    eligible = free_tier_instance_types()
    for candidate in _PREFERENCE:
        if candidate in eligible:
            return candidate
    return eligible[0]
