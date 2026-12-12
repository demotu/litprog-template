"""The pre-render hook in document/_quarto.yml must never stop a render."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import write

REPO = Path(__file__).resolve().parents[1]
HOOK = REPO / "document" / "_freshness.ts"
QUARTO = shutil.which("quarto")
pytestmark = pytest.mark.skipif(QUARTO is None, reason="Quarto is not installed")


def run_hook(
    cwd: Path, path_env: str, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PATH": path_env, **(extra_env or {})}
    return subprocess.run(
        [QUARTO, "run", str(HOOK)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_hook_is_configured():
    assert "pre-render: _freshness.ts" in (REPO / "document/_quarto.yml").read_text()


def test_hook_without_uv(tmp_path):
    path = os.pathsep.join(
        p
        for p in os.environ["PATH"].split(os.pathsep)
        if p and not shutil.which("uv", path=p)
    )
    result = run_hook(tmp_path, path)
    assert result.returncode == 0, result.stderr
    assert "freshness check skipped" in result.stdout


def test_hook_when_uv_fails(tmp_path):
    write(tmp_path, "pyproject.toml", "[project\n")  # unparsable
    result = run_hook(tmp_path, os.environ["PATH"])
    assert result.returncode == 0, result.stderr
    assert "freshness check skipped" in result.stdout


def test_hook_warns_when_outputs_are_outdated(project):
    pyproject = project / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text(encoding="utf-8").replace(
            'name = "demo"\n', 'name = "demo"\nversion = "0.1.0"\n'
        ),
        encoding="utf-8",
    )
    env = {"UV_PROJECT_ENVIRONMENT": str(REPO / ".venv")}
    result = run_hook(project / "document", os.environ["PATH"], extra_env=env)
    assert result.returncode == 0, result.stderr
    assert "Warning:" in result.stdout
    assert "uv run doc-compute --outdated" in result.stdout


def test_nested_include_matches_quarto(project):
    from my_project.check import expand_includes

    doc = project / "document"
    source = "{{< include parts/_outer.qmd >}}\n"
    write(doc, "index.qmd", source)
    write(doc, "parts/_outer.qmd", "{{< include _inner.qmd >}}\n")
    write(doc, "_inner.qmd", "MainDirectoryMarker\n")
    write(doc, "parts/_inner.qmd", "WrongDirectoryMarker\n")
    result = subprocess.run(
        [QUARTO, "render", "index.qmd", "--to", "html"],
        cwd=doc,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    for text in (
        expand_includes(source, doc),
        (doc / "index.html").read_text(encoding="utf-8"),
    ):
        assert "MainDirectoryMarker" in text
        assert "WrongDirectoryMarker" not in text
