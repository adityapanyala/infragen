"""Unit tests for the deterministic project scanner, using tmp_path fixtures."""

import json

from infragen.tools.scanner import scan


def _write(path, content=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_vite_react_frontend_detected(tmp_path):
    _write(
        tmp_path / "frontend" / "package.json",
        json.dumps({
            "dependencies": {"react": "^18.0.0"},
            "devDependencies": {"vite": "^5.0.0"},
            "scripts": {"build": "vite build"},
        }),
    )
    spec = scan(tmp_path)
    assert spec.frontend is not None
    assert spec.frontend.framework == "react"
    assert spec.frontend.build_command == "npm run build"
    assert spec.frontend.build_output_dir == "dist"


def test_fastapi_backend_detected_with_entry_point(tmp_path):
    _write(tmp_path / "backend" / "requirements.txt", "fastapi\nuvicorn\n")
    _write(
        tmp_path / "backend" / "main.py",
        "from fastapi import FastAPI\napp = FastAPI()\n",
    )
    spec = scan(tmp_path)
    assert spec.backend is not None
    assert spec.backend.framework == "fastapi"
    assert spec.backend.entry_point == "main.py"
    assert spec.backend.port == 8000
    assert spec.backend.has_dockerfile is False


def test_flask_default_port(tmp_path):
    _write(tmp_path / "requirements.txt", "flask==3.0\n")
    _write(tmp_path / "app.py", "from flask import Flask\napp = Flask(__name__)\n")
    spec = scan(tmp_path)
    assert spec.backend is not None
    assert spec.backend.framework == "flask"
    assert spec.backend.port == 5000


def test_fullstack_repo_detects_both(tmp_path):
    _write(
        tmp_path / "frontend" / "package.json",
        json.dumps({"dependencies": {"react": "^18"}, "scripts": {"build": "x"}}),
    )
    _write(tmp_path / "backend" / "requirements.txt", "fastapi\n")
    _write(tmp_path / "backend" / "main.py", "from fastapi import FastAPI\napp = FastAPI()\n")
    _write(tmp_path / "backend" / "Dockerfile", "FROM python:3.11\n")
    spec = scan(tmp_path)
    assert spec.frontend is not None
    assert spec.backend is not None
    assert spec.backend.has_dockerfile is True


def test_static_site_detected(tmp_path):
    _write(tmp_path / "index.html", "<html></html>")
    spec = scan(tmp_path)
    assert spec.frontend is not None
    assert spec.frontend.framework == "static"
    assert spec.frontend.build_command is None


def test_empty_repo_detects_nothing(tmp_path):
    spec = scan(tmp_path)
    assert spec.frontend is None
    assert spec.backend is None


def test_multiple_entry_points_recorded_as_candidates(tmp_path):
    _write(tmp_path / "requirements.txt", "fastapi\n")
    _write(tmp_path / "main.py", "from fastapi import FastAPI\napp = FastAPI()\n")
    _write(tmp_path / "admin.py", "from fastapi import FastAPI\napp = FastAPI()\n")
    spec = scan(tmp_path)
    assert spec.backend is not None
    assert len(spec.backend.candidates) == 2
