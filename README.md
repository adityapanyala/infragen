# InfraGen

Multi-agent CLI that takes a plain-English description of your app and deploys it to the **AWS or GCP free tier** — generates Terraform, provisions infrastructure, and pushes your code, with a review-and-confirm gate before anything runs.

> ⚠️ Work in progress — being built phase by phase.

## Install (development)

```bash
git clone https://github.com/adityapanyala/infragen.git
cd infragen
pip install -e ".[dev]"
cp .env.example .env   # add your free Groq API key
```

## Usage

```bash
infragen              # interactive REPL
infragen deploy       # scan project → generate Terraform → review → deploy
infragen destroy      # tear down (with confirmation)
infragen doctor       # check terraform/aws/gcloud prerequisites
infragen --help
```

## How it works

A team of LLM agents (running on Groq's free tier) collaborate: a project scanner detects your framework, a Terraform writer generates HCL, a **deterministic free-tier guardrail** blocks anything that would cost money, a validator loops until `terraform validate` passes, and a review gate shows you the real `terraform plan` output before you confirm.
