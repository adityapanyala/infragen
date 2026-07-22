"""Explainer agent — plain-English summaries of Terraform files."""

from __future__ import annotations

from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from infragen import config
from infragen.tools.llm import get_llm

_SYSTEM_PROMPT = """You explain Terraform configurations to developers who may not \
know Terraform. Be concrete and brief. Structure the answer as markdown:

## What gets deployed
One bullet per resource, in dependency order, each explaining WHAT it is and WHY \
it's there (e.g. "an S3 bucket configured as a public static website - hosts the \
frontend files").

## How it connects
2-4 sentences on how the pieces talk to each other (network path, ports, policies).

## Free tier impact
For each billable service, state the relevant free tier limit and whether this \
config stays inside it. Relevant limits:
{quotas}

Do not invent resources that are not in the file. If something looks risky or \
unusual, say so plainly."""


def read_tf(path: str | Path) -> str:
    """Read a .tf file, or concatenate all .tf files in a directory."""
    path = Path(path)
    if path.is_file():
        return path.read_text(encoding="utf-8")
    files = sorted(path.glob("*.tf"))
    if not files:
        raise FileNotFoundError(f"no .tf files found at {path}")
    return "\n\n".join(
        f"# --- {f.name} ---\n{f.read_text(encoding='utf-8')}" for f in files
    )


def explain(path: str | Path) -> str:
    hcl = read_tf(path)
    quotas = "\n".join(
        f"- {cloud} {service}: {limit}"
        for cloud, services in config.FREE_TIER_QUOTAS.items()
        for service, limit in services.items()
    )
    response = get_llm(fast=True).invoke([
        SystemMessage(content=_SYSTEM_PROMPT.format(quotas=quotas)),
        HumanMessage(content=hcl),
    ])
    return response.content
