import runpy
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import write

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts/rename_project.py"
if not SCRIPT.exists():  # deleted after renaming, as the script allows
    pytest.skip("scripts/rename_project.py was removed", allow_module_level=True)
# The placeholder names come from the script: the rename rewrites this file
# too, so writing them out here would break the test in renamed projects.
_names = runpy.run_path(str(SCRIPT))
OLD_NAME, OLD_PACKAGE = _names["OLD_NAME"], _names["OLD_PACKAGE"]
TEMPLATE_LICENSE = _names["TEMPLATE_LICENSE"]
TEMPLATE_REPOSITORY = _names["TEMPLATE_REPOSITORY"]

# Some tests check the template itself; projects made from it skip them.
template_only = pytest.mark.skipif(
    not (REPO / "src" / OLD_PACKAGE).is_dir(),
    reason="checks the template itself, not a project made from it",
)


def test_rename_updates_names_and_package(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        f'[project]\nname = "{OLD_NAME}"\n[project.scripts]\n'
        f'doc-check = "{OLD_PACKAGE}.check:main"\n'
        f'[tool.doc-check]\npackage = "src/{OLD_PACKAGE}"\n',
    )
    write(tmp_path, f"src/{OLD_PACKAGE}/__init__.py", "")
    write(tmp_path, "notebooks/analysis.py", f"from {OLD_PACKAGE}.analysis import x\n")
    write(tmp_path, "document/_build/search.json", f'"{OLD_PACKAGE} stays"\n')
    write(tmp_path, "LICENSE", f"{TEMPLATE_LICENSE}\n\nCopyright (c) 2026\n")
    write(
        tmp_path,
        "CITATION.cff",
        f'cff-version: 1.2.0\nrepository-code: "{TEMPLATE_REPOSITORY}"\n',
    )
    script = write(tmp_path, "scripts/rename_project.py", "")
    shutil.copy(SCRIPT, script)

    def run():
        return subprocess.run(
            [sys.executable, "scripts/rename_project.py", "weather-study"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
        )

    first = run()
    assert first.returncode == 0, first.stderr
    assert "uv run doc-compute" in first.stdout
    assert (tmp_path / "src/weather_study").is_dir()
    pyproject = (tmp_path / "pyproject.toml").read_text()
    assert "weather_study.check:main" in pyproject
    assert 'package = "src/weather_study"' in pyproject
    assert "weather_study" in (tmp_path / "notebooks/analysis.py").read_text()
    assert OLD_PACKAGE in (tmp_path / "document/_build/search.json").read_text()
    # The template's license is not the project's: the project picks its own.
    assert not (tmp_path / "LICENSE").exists()
    assert "license" in first.stdout.lower()
    # Its citation file describes the template, not the project.
    assert not (tmp_path / "CITATION.cff").exists()
    assert run().returncode != 0


def test_rename_keeps_a_license_and_citation_the_user_chose(tmp_path):
    write(tmp_path, f"src/{OLD_PACKAGE}/__init__.py", "")
    write(tmp_path, "LICENSE", "Creative Commons Attribution 4.0 International\n")
    citation = 'cff-version: 1.2.0\ntitle: "My thesis"\n'
    write(tmp_path, "CITATION.cff", citation)
    script = write(tmp_path, "scripts/rename_project.py", "")
    shutil.copy(SCRIPT, script)
    result = subprocess.run(
        [sys.executable, "scripts/rename_project.py", "weather-study"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "LICENSE").read_text().startswith("Creative Commons")
    assert (tmp_path / "CITATION.cff").read_text() == citation


@template_only
def test_template_license_asks_for_no_attribution():
    """MIT No Attribution: projects can drop it without keeping any notice."""
    assert (REPO / "LICENSE").read_text().startswith("MIT No Attribution\n")


@template_only
def test_template_citation_is_valid_and_matches_the_license():
    """CITATION.cff feeds GitHub's citation button and Zenodo's record."""
    import yaml

    citation = yaml.safe_load((REPO / "CITATION.cff").read_text(encoding="utf-8"))
    for key in ("cff-version", "message", "title", "authors"):
        assert citation.get(key), key
    assert citation["license"] == "MIT-0"
    assert citation["repository-code"] == TEMPLATE_REPOSITORY


@template_only
def test_pyproject_declares_no_license():
    """pyproject.toml describes the user's project, so it names no license."""
    project = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]
    assert "license" not in project
    assert "license-files" not in project


def test_this_test_survives_the_rename():
    """The rename rewrites every .py file, this one included."""
    text = Path(__file__).read_text(encoding="utf-8")
    assert OLD_PACKAGE not in text and OLD_NAME not in text


@pytest.mark.parametrize(
    "bad_name", ["class", "my--study", "a", "aux", "COM1", OLD_NAME]
)
def test_rename_rejects_invalid_names(tmp_path, bad_name):
    write(tmp_path, f"src/{OLD_PACKAGE}/__init__.py", "")
    script = write(tmp_path, "scripts/rename_project.py", "")
    shutil.copy(SCRIPT, script)
    result = subprocess.run(
        [sys.executable, "scripts/rename_project.py", bad_name],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0


@template_only
def test_renamed_repo_stays_ruff_clean(tmp_path):
    ruff = shutil.which("ruff")
    if ruff is None:
        pytest.skip("ruff is not installed")
    dst = tmp_path / "repo"
    shutil.copytree(
        REPO,
        dst,
        ignore=shutil.ignore_patterns(
            ".git",
            ".venv",
            "__pycache__",
            ".pytest_cache",
            ".ruff_cache",
            ".quarto",
            "_build",
            "__marimo__",
            ".DS_Store",
        ),
    )
    renamed = subprocess.run(
        [sys.executable, "scripts/rename_project.py", "longitudinal-temperature-study"],
        cwd=dst,
        capture_output=True,
        text=True,
    )
    assert renamed.returncode == 0, renamed.stderr
    checked = subprocess.run(
        [ruff, "check", "."], cwd=dst, capture_output=True, text=True
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    formatted = subprocess.run(
        [ruff, "format", "--check", "."], cwd=dst, capture_output=True, text=True
    )
    assert formatted.returncode == 0, formatted.stdout + formatted.stderr
