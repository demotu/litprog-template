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


def run_hook(cwd: Path, path_env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [QUARTO, "run", str(HOOK)],
        cwd=cwd,
        env={**os.environ, "PATH": path_env},
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_hook_is_configured():
    assert "pre-render: _freshness.ts" in (REPO / "document/_quarto.yml").read_text()


def test_hook_without_uv(tmp_path):
    uv = shutil.which("uv")
    uv_dir = str(Path(uv).parent) if uv else None
    path = os.pathsep.join(
        p for p in os.environ["PATH"].split(os.pathsep) if p and p != uv_dir
    )
    result = run_hook(tmp_path, path)
    assert result.returncode == 0, result.stderr
    assert "freshness check skipped" in result.stdout


def test_hook_when_uv_fails(tmp_path):
    write(tmp_path, "pyproject.toml", "[project\n")  # unparsable
    result = run_hook(tmp_path, os.environ["PATH"])
    assert result.returncode == 0, result.stderr
    assert "freshness check skipped" in result.stdout
