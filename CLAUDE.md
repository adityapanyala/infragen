# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
pip install -e ".[dev]"        # install for development (hatchling, editable)
python -m pytest tests/ -q     # run all tests (no API key or network needed)
python -m pytest tests/test_free_tier.py -q   # single test file
infragen                       # interactive REPL
infragen deploy --dry-run PATH # full pipeline without applying anything
infragen doctor                # check terraform/aws/gcloud/groq prerequisites
```

A `GROQ_API_KEY` in `.env` (see `.env.example`) is required for anything that calls an LLM (REPL, deploy, explain, translate). The unit tests never call LLMs.

## Architecture

InfraGen generates free-tier Terraform from natural language and deploys full-stack apps. The core design rule: **anything safety- or correctness-critical is deterministic code; LLMs only generate and explain.**

- `infragen/graph.py` — LangGraph `StateGraph`: `tf_write -> guardrail -> validate` with conditional edges looping failures back to the writer (max 3 attempts, `MAX_ATTEMPTS`). `InfraGenState` is the shared typed state. Node imports are local inside `build_generate_graph()` so importing the module never requires an API key.
- `infragen/agents/` — graph nodes and CLI-facing agents. `tf_writer.py` is the only LLM node in the generate loop; `free_tier_guard.py` and `validator.py` are deterministic wrappers that convert findings/errors into rewrite feedback strings. `deployment_planner.py` builds the post-apply step list deterministically from the app spec + terraform outputs (raises `MissingOutputError` if the generated HCL didn't emit a required output). `review.py` renders the pre-apply gate from real `terraform plan` output — never from LLM summaries.
- `infragen/tools/` — no LLM calls except `llm.py`, which is the single ChatGroq factory: it validates configured model IDs against Groq's live `/models` endpoint (Groq deprecates models often — candidates + fallbacks live in `config.py`, never hardcode model IDs in agents) and sets retry/backoff. `free_tier.py` parses HCL with python-hcl2 against the rule tables in `config.py`. `terraform.py` wraps the terraform CLI; results are returned as data (`TerraformResult`), not exceptions, because failures feed the rewrite loop.
- `infragen/main.py` — Typer CLI. `deploy` orchestrates: scan -> generate graph -> plan -> review panel -> confirm -> apply -> deploy steps -> README generation. The confirm gate is CLI-level, not a graph node.
- All generated artifacts live in `.infragen/` inside the *user's* project (main.tf, tfstate, deploy_steps.json, README.md) — this makes redeploys idempotent and gives `destroy` its target.

## Gotchas (learned the hard way)

- **python-hcl2 quirk:** the installed version wraps keys/strings in literal quote chars (`'"aws_instance"'`) and injects `__is_block__` keys — `free_tier.py::_clean` handles this; don't parse HCL elsewhere without it.
- **Windows encoding:** legacy consoles are cp1252 and LLM output contains arbitrary Unicode. `main.py` reconfigures stdout/stderr with `errors="replace"` at import. Keep hardcoded CLI strings ASCII (use `PASS`/`FAIL`/`WARN`, `->` not arrows).
- **BOM tolerance:** files created by PowerShell/Windows editors carry a UTF-8 BOM; read JSON with `encoding="utf-8-sig"` (see `scanner.py`).
- **terraform init must run before every validate** (not just once): each LLM rewrite can introduce new providers.
- **The TF writer prompt pins AWS provider ~> 5.0 syntax** (e.g. `aws_subnets` not `aws_subnet_ids`) because models emit outdated Terraform; extend that list in `agents/tf_writer.py` when new deprecated-syntax failures appear.
- The writer prompt also forbids refusals (paid resources get substituted, not rejected) and `free_tier_guard.py` catches non-HCL output via `HclParseError` and loops it back as feedback.

## Gotchas from the first real AWS deploy

- **Free tier is account-specific** since AWS's 2025 plan change (new accounts reject `t2.micro`). Never hardcode instance types in the deploy path — `tools/aws_info.py` queries `describe-instance-types --filters free-tier-eligible=true` at deploy time.
- **S3 ACLs are dead:** any `acl` usage fails apply on modern buckets (`BucketOwnerEnforced`). Public access only via `aws_s3_bucket_public_access_block` + `aws_s3_bucket_policy`. `aws_s3_bucket.website_endpoint` is null in provider v5 — the URL comes from `aws_s3_bucket_website_configuration`.
- **Windows ssh keys:** terraform's `file_permission = "0600"` doesn't translate to Windows ACLs and OpenSSH rejects the key ("bad permissions"). The planner inserts `icacls` steps (`/inheritance:r` + `/grant:r user:R`) before any scp/ssh.
- **Remote python installs go through a venv** — `--break-system-packages` errors on old pip (Ubuntu 20.04) but is required on new (PEP 668); a venv sidesteps both. The start step verifies the server with an in-instance curl and fails loudly with the app.log tail — a silent `nohup ... &` must never report success.
- **Never `pkill -f <name>` from an ssh command whose text contains `<name>`** — it matches its own command line and kills the ssh session (exit 255). Restart servers by port: `sudo fuser -k <port>/tcp` (needs `psmisc`).
- **`deploy` reuses `.infragen/main.tf` when present** (`--regenerate` to override): regenerating renames resources and terraform churns the entire stack — it once destroyed a healthy EC2 instance just to recreate it under a new name.

## Free-tier rules

`config.py` holds `FreeTierRule` tables (AWS + GCP) consumed by `tools/free_tier.py`. When adding a rule: attribute-based rules list `allowed_values` + a `suggestion` substitute; `attribute=None` means the resource type is never free (NAT gateways, Cloud SQL). Add a unit test in `tests/test_free_tier.py` for every new rule.
