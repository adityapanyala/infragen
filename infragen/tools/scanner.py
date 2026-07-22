"""Deterministic project scanner.

Inspects a repo to detect frontend/backend frameworks, build commands,
entry points, and ports — producing the structured app spec the TF Writer
and Deployment Planner consume. The LLM agent layer only resolves
ambiguities this scan cannot (e.g. two candidate entry points).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

_FRONTEND_DIR_HINTS = ("frontend", "client", "web", "ui", ".")
_BACKEND_DIR_HINTS = ("backend", "server", "api", "app", ".")


@dataclass
class FrontendSpec:
    path: str
    framework: str            # react | vue | nextjs | static
    build_command: str | None # None for plain static sites
    build_output_dir: str | None


@dataclass
class BackendSpec:
    path: str
    framework: str            # fastapi | flask | django
    entry_point: str | None   # e.g. "main.py"
    port: int
    has_dockerfile: bool
    candidates: list[str] = field(default_factory=list)  # other possible entry points


@dataclass
class AppSpec:
    root: str
    frontend: FrontendSpec | None = None
    backend: BackendSpec | None = None

    def as_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), indent=2)


def _detect_frontend(directory: Path) -> FrontendSpec | None:
    pkg_file = directory / "package.json"
    if pkg_file.is_file():
        try:
            # utf-8-sig: tolerate the BOM that Windows editors/PowerShell add
            pkg = json.loads(pkg_file.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            return None
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        scripts = pkg.get("scripts", {})

        if "next" in deps:
            framework, output_dir = "nextjs", ".next"
        elif "react" in deps:
            framework = "react"
            output_dir = "dist" if "vite" in deps else "build"
        elif "vue" in deps:
            framework, output_dir = "vue", "dist"
        else:
            return None

        build_command = "npm run build" if "build" in scripts else None
        return FrontendSpec(
            path=str(directory),
            framework=framework,
            build_command=build_command,
            build_output_dir=output_dir,
        )

    if (directory / "index.html").is_file():
        return FrontendSpec(
            path=str(directory), framework="static", build_command=None, build_output_dir="."
        )
    return None


_PY_FRAMEWORKS = {
    "fastapi": ("fastapi", 8000),
    "django": ("django", 8000),
    "flask": ("flask", 5000),
}


def _read_requirements(directory: Path) -> str:
    text = ""
    req = directory / "requirements.txt"
    if req.is_file():
        text += req.read_text(encoding="utf-8", errors="ignore").lower()
    pyproject = directory / "pyproject.toml"
    if pyproject.is_file():
        text += pyproject.read_text(encoding="utf-8", errors="ignore").lower()
    return text


def _find_entry_points(directory: Path, framework: str) -> list[str]:
    if framework == "django":
        return [str(p.relative_to(directory)) for p in directory.glob("manage.py")]
    candidates = []
    pattern = re.compile(r"^\s*app\s*=\s*(FastAPI|Flask)\(", re.MULTILINE)
    for py_file in sorted(directory.glob("*.py")) + sorted(directory.glob("*/[!.]*.py")):
        try:
            if pattern.search(py_file.read_text(encoding="utf-8", errors="ignore")):
                candidates.append(str(py_file.relative_to(directory)))
        except OSError:
            continue
    return candidates


def _detect_backend(directory: Path) -> BackendSpec | None:
    requirements = _read_requirements(directory)
    if not requirements:
        return None
    for keyword, (framework, port) in _PY_FRAMEWORKS.items():
        if keyword in requirements:
            entries = _find_entry_points(directory, framework)
            return BackendSpec(
                path=str(directory),
                framework=framework,
                entry_point=entries[0] if entries else None,
                port=port,
                has_dockerfile=(directory / "Dockerfile").is_file(),
                candidates=entries,
            )
    return None


def scan(root: str | Path) -> AppSpec:
    """Scan a project root for frontend and backend components."""
    root = Path(root).resolve()
    spec = AppSpec(root=str(root))

    for hint in _FRONTEND_DIR_HINTS:
        candidate = (root / hint).resolve()
        if candidate.is_dir():
            frontend = _detect_frontend(candidate)
            if frontend:
                spec.frontend = frontend
                break

    for hint in _BACKEND_DIR_HINTS:
        candidate = (root / hint).resolve()
        if candidate.is_dir():
            # Don't classify the detected frontend dir as the backend too.
            if spec.frontend and str(candidate) == spec.frontend.path:
                continue
            backend = _detect_backend(candidate)
            if backend:
                spec.backend = backend
                break

    return spec
