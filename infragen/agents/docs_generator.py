"""Docs Generator agent — writes a README for the deployed infrastructure."""

from __future__ import annotations

from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from infragen.tools.llm import get_llm

_SYSTEM_PROMPT = """Write a README.md for infrastructure that was just deployed with \
the infragen CLI. Sections, in order:

# <short project title>
## What is deployed
## Live URLs / endpoints  (from the terraform outputs given)
## Prerequisites          (terraform, aws/gcloud CLI authenticated)
## Redeploying            (`infragen deploy` is idempotent - updates in place)
## Free tier impact       (which limits apply; state it costs $0/month within them)
## Cleanup                (`infragen destroy` removes everything; warn that free \
tier hours are finite - do not leave unused instances running)

Be accurate to the given Terraform and outputs - do not invent resources or URLs. \
Output only the markdown."""


def generate_readme(workdir: str | Path, outputs: dict[str, str]) -> Path:
    """Generate .infragen/README.md from the deployed config + outputs."""
    workdir = Path(workdir)
    hcl = (workdir / "main.tf").read_text(encoding="utf-8")
    outputs_text = "\n".join(f"{k} = {v}" for k, v in outputs.items()) or "(none)"

    response = get_llm(fast=True).invoke([
        SystemMessage(content=_SYSTEM_PROMPT),
        HumanMessage(content=f"Terraform:\n{hcl}\n\nTerraform outputs:\n{outputs_text}"),
    ])
    readme = workdir / "README.md"
    readme.write_text(response.content, encoding="utf-8")
    return readme
