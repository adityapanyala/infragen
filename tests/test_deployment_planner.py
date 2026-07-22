"""Unit tests for the deterministic deployment step builder."""

import pytest

from infragen.agents.deployment_planner import MissingOutputError, build_steps
from infragen.tools.scanner import AppSpec, BackendSpec, FrontendSpec


def _fullstack_spec():
    return AppSpec(
        root="/proj",
        frontend=FrontendSpec(
            path="/proj/frontend", framework="react",
            build_command="npm run build", build_output_dir="dist",
        ),
        backend=BackendSpec(
            path="/proj/backend", framework="fastapi",
            entry_point="main.py", port=8000, has_dockerfile=False,
        ),
    )


OUTPUTS = {
    "frontend_bucket_name": "my-bucket",
    "frontend_website_url": "http://my-bucket.s3-website.amazonaws.com",
    "backend_public_ip": "54.1.2.3",
    "backend_ssh_user": "ubuntu",
}


def _without_key_perm(steps):
    return [s for s in steps if "SSH key permissions" not in s.description]


def test_fullstack_aws_steps_in_order():
    steps = _without_key_perm(build_steps(_fullstack_spec(), "aws", OUTPUTS, "/proj/.infragen"))
    descriptions = [s.description for s in steps]
    assert "build frontend" in descriptions[0]
    assert "s3://my-bucket" in descriptions[1]
    assert "54.1.2.3" in descriptions[2]
    assert "upload backend code" in descriptions[3]
    assert "start fastapi" in descriptions[4]


def test_backend_deploy_includes_key_permission_hardening():
    steps = build_steps(_fullstack_spec(), "aws", OUTPUTS, "/proj/.infragen")
    perm_steps = [s for s in steps if "SSH key permissions" in s.description]
    assert perm_steps, "expected key-permission steps before ssh/scp"
    first_ssh_index = next(i for i, s in enumerate(steps) if s.argv[0] in ("scp", "ssh"))
    assert all(steps.index(p) < first_ssh_index for p in perm_steps)


def test_s3_sync_command_correct():
    steps = build_steps(_fullstack_spec(), "aws", OUTPUTS, "/proj/.infragen")
    sync = steps[1]
    assert sync.argv[:3] == ["aws", "s3", "sync"]
    assert "s3://my-bucket" in sync.argv


def test_uvicorn_module_derived_from_entry_point():
    spec = _fullstack_spec()
    spec.backend.entry_point = "app/main.py"
    steps = build_steps(spec, "aws", OUTPUTS, "/proj/.infragen")
    ssh_step = steps[-1]
    assert "uvicorn app.main:app" in ssh_step.argv[-1]


def test_key_permission_steps_per_platform():
    from infragen.agents.deployment_planner import _key_permission_steps

    windows_steps = _key_permission_steps("k.pem", windows=True)
    assert windows_steps[0].argv[0] == "icacls"
    posix_steps = _key_permission_steps("k.pem", windows=False)
    assert posix_steps[0].argv[:2] == ["chmod", "600"]


def test_missing_bucket_output_raises():
    outputs = {k: v for k, v in OUTPUTS.items() if k != "frontend_bucket_name"}
    with pytest.raises(MissingOutputError):
        build_steps(_fullstack_spec(), "aws", outputs, "/proj/.infragen")


def test_backend_only_no_frontend_steps():
    spec = _fullstack_spec()
    spec.frontend = None
    steps = build_steps(spec, "aws", OUTPUTS, "/proj/.infragen")
    assert all("frontend" not in s.description for s in steps)
    assert len(_without_key_perm(steps)) == 3


def test_gcp_uses_gsutil():
    spec = _fullstack_spec()
    spec.backend = None
    steps = build_steps(spec, "gcp", OUTPUTS, "/proj/.infragen")
    assert steps[-1].argv[0] == "gsutil"


def test_flask_run_command():
    spec = _fullstack_spec()
    spec.backend = BackendSpec(
        path="/proj/backend", framework="flask",
        entry_point="app.py", port=5000, has_dockerfile=False,
    )
    steps = build_steps(spec, "aws", OUTPUTS, "/proj/.infragen")
    assert "flask --app app run" in steps[-1].argv[-1]
    assert "--port 5000" in steps[-1].argv[-1]
