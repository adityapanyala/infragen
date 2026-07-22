"""Deployment Planner — builds the ordered, structured step list that the
deployer executes after terraform apply.

Deterministic: steps are derived from the scanned app spec + terraform
outputs. Steps are plain data (JSON-serializable) so the review panel can
show exactly what will run, and `.infragen/deploy_steps.json` records it.
"""

from __future__ import annotations

import getpass
import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path

from infragen.tools.scanner import AppSpec

SSH_OPTS = ["-i", "{key_path}", "-o", "StrictHostKeyChecking=accept-new"]


@dataclass
class Step:
    description: str
    argv: list[str]              # command + args (no shell), placeholders resolved
    cwd: str | None = None
    shell: bool = False          # npm on Windows needs shell resolution
    env: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


class MissingOutputError(RuntimeError):
    """A terraform output the deploy steps depend on was not produced."""


def _require(outputs: dict[str, str], name: str) -> str:
    value = outputs.get(name, "").strip()
    if not value:
        raise MissingOutputError(
            f"terraform output '{name}' is missing or empty - cannot build deploy steps"
        )
    return value


def _key_permission_steps(key_path: str, windows: bool | None = None) -> list[Step]:
    """Restrict the SSH key so OpenSSH accepts it.

    Terraform's file_permission=0600 does not translate to Windows ACLs, and
    Windows OpenSSH refuses keys readable by other users ("bad permissions").
    """
    if windows is None:
        windows = os.name == "nt"
    if windows:
        user = getpass.getuser()
        return [
            Step(
                description="restrict SSH key permissions (remove inherited ACLs)",
                argv=["icacls", key_path, "/inheritance:r"],
            ),
            Step(
                description=f"restrict SSH key permissions (grant only {user})",
                argv=["icacls", key_path, "/grant:r", f"{user}:R"],
            ),
        ]
    return [Step(description="restrict SSH key permissions", argv=["chmod", "600", key_path])]


def build_steps(spec: AppSpec, provider: str, outputs: dict[str, str], workdir: str | Path) -> list[Step]:
    steps: list[Step] = []
    workdir = Path(workdir)

    if spec.frontend:
        f = spec.frontend
        if f.build_command:
            steps.append(Step(
                description=f"build frontend ({f.framework})",
                argv=f.build_command.split(),
                cwd=f.path,
                shell=True,   # npm/npx are .cmd shims on Windows
            ))
        build_dir = str(Path(f.path) / (f.build_output_dir or "."))
        bucket = _require(outputs, "frontend_bucket_name")
        if provider == "aws":
            steps.append(Step(
                description=f"upload frontend to s3://{bucket}",
                argv=["aws", "s3", "sync", build_dir, f"s3://{bucket}", "--delete"],
                shell=True,
            ))
        else:
            steps.append(Step(
                description=f"upload frontend to gs://{bucket}",
                argv=["gsutil", "-m", "rsync", "-r", "-d", build_dir, f"gs://{bucket}"],
                shell=True,
            ))

    if spec.backend:
        b = spec.backend
        ip = _require(outputs, "backend_public_ip")
        user = outputs.get("backend_ssh_user", "ubuntu").strip() or "ubuntu"
        key_path = str(workdir / "infragen_key.pem")
        ssh_opts = [opt.format(key_path=key_path) for opt in SSH_OPTS]
        steps.extend(_key_permission_steps(key_path))
        module = (b.entry_point or "main.py").replace("\\", "/").removesuffix(".py").replace("/", ".")

        steps.append(Step(
            description=f"copy backend code to {user}@{ip}",
            # rm first: scp -r into an existing dir would nest a copy inside it
            argv=["ssh", *ssh_opts, f"{user}@{ip}", f"rm -rf /home/{user}/app"],
        ))
        steps.append(Step(
            description=f"upload backend code",
            argv=["scp", *ssh_opts, "-r", b.path, f"{user}@{ip}:/home/{user}/app"],
        ))
        # A venv sidesteps PEP 668 (--break-system-packages exists only on new
        # pip and errors on old pip) and works on every Ubuntu version.
        setup = (
            f"cd /home/{user}/app && "
            "sudo apt-get update -qq && "
            "sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv python3-pip psmisc && "
            "python3 -m venv .venv && "
            ".venv/bin/pip install -q --upgrade pip && "
            ".venv/bin/pip install -q -r requirements.txt "
        )
        if b.framework == "django":
            run_cmd = f"nohup .venv/bin/python manage.py runserver 0.0.0.0:{b.port} > app.log 2>&1 &"
        elif b.framework == "flask":
            run_cmd = f"nohup .venv/bin/python -m flask --app {module} run --host 0.0.0.0 --port {b.port} > app.log 2>&1 &"
        else:  # fastapi
            setup += "&& .venv/bin/pip install -q uvicorn "
            run_cmd = f"nohup .venv/bin/python -m uvicorn {module}:app --host 0.0.0.0 --port {b.port} > app.log 2>&1 &"
        # Verify the server responds (any HTTP status counts) or fail loudly
        # with the log tail - a silent nohup must not report success.
        verify = (
            f"sleep 4; curl -s -o /dev/null http://127.0.0.1:{b.port}/ "
            f"&& echo BACKEND_UP || (echo BACKEND_FAILED; tail -n 30 app.log; exit 1)"
        )
        steps.append(Step(
            description=f"install dependencies and start {b.framework} on port {b.port}",
            # Stop any previous server by PORT (fuser), never by process name:
            # pkill -f would match this very ssh command line and kill itself.
            argv=["ssh", *ssh_opts, f"{user}@{ip}",
                  f"{setup}&& sudo fuser -k {b.port}/tcp 2>/dev/null || true; sleep 1; {run_cmd} {verify}"],
        ))

    return steps


def save_steps(steps: list[Step], workdir: str | Path) -> Path:
    path = Path(workdir) / "deploy_steps.json"
    path.write_text(json.dumps([s.as_dict() for s in steps], indent=2), encoding="utf-8")
    return path
