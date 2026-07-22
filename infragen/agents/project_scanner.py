"""Project Scanner agent — wraps the deterministic scan and describes the
detected app for the TF Writer. Ambiguities (multiple entry points) are
surfaced rather than silently guessed wrong.
"""

from __future__ import annotations

from pathlib import Path

from infragen.tools.scanner import AppSpec, scan


def scan_project(root: str | Path = ".") -> tuple[AppSpec, list[str]]:
    """Scan and return (spec, notes) where notes are human-facing caveats."""
    spec = scan(root)
    notes: list[str] = []
    if spec.backend and len(spec.backend.candidates) > 1:
        notes.append(
            f"multiple backend entry points found {spec.backend.candidates}; "
            f"using '{spec.backend.entry_point}'"
        )
    return spec, notes


def describe_for_writer(spec: AppSpec, provider: str, instance_type: str = "t3.micro") -> str:
    """Build the TF Writer request for a full app deploy, including the exact
    terraform outputs the deployment steps rely on."""
    parts: list[str] = ["Deploy this application to the free tier:"]
    outputs_needed: list[str] = []

    if spec.frontend:
        f = spec.frontend
        parts.append(
            f"- Static frontend: {f.framework} app at '{f.path}'"
            + (f", built with `{f.build_command}` into '{f.build_output_dir}/'" if f.build_command else "")
            + ". Host it on "
            + ("an S3 bucket configured as a static website (public read via bucket policy, "
               "website configuration with index.html)." if provider == "aws"
               else "a public Cloud Storage bucket with website configuration.")
        )
        outputs_needed += (
            ['output "frontend_bucket_name" (the bucket name)',
             'output "frontend_website_url" (the website endpoint URL)']
        )

    if spec.backend:
        b = spec.backend
        parts.append(
            f"- Python backend: {b.framework} app at '{b.path}', entry point '{b.entry_point}', "
            f"listening on port {b.port}. Host it on "
            + (f"a {instance_type} EC2 instance (ubuntu AMI via data source; pick the AMI "
               f"architecture matching the instance type) with a security group "
               f"allowing inbound tcp {b.port} and 22. Create a tls_private_key + aws_key_pair "
               f"and write the private key to a local_file named 'infragen_key.pem' with the "
               f"file permission 0600." if provider == "aws"
               else f"an e2-micro compute instance with ubuntu image, firewall allowing tcp {b.port} and 22.")
        )
        outputs_needed += (
            ['output "backend_public_ip" (the instance public IP)',
             'output "backend_ssh_user" (value "ubuntu")']
        )

    if outputs_needed:
        parts.append("REQUIRED terraform outputs (exact names): " + "; ".join(outputs_needed))
    return "\n".join(parts)
