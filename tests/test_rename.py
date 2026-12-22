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
# Keep exercising the same placeholder names in renamed projects.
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
    # These share template markers but are customized.
    assert (
        tmp_path / "LICENSE"
    ).read_text() == f"{TEMPLATE_LICENSE}\n\nCopyright (c) 2026\n"
    assert TEMPLATE_REPOSITORY in (tmp_path / "CITATION.cff").read_text()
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
def test_rename_removes_only_the_template_readme_sections():
    remove = _names["remove_template_sections"]
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    cleaned = remove(readme)
    assert "\n## Credits\n" in cleaned
    for gone in ("## License", "## Citation", "](LICENSE)", "CITATION.cff)", "zenodo"):
        assert gone in readme and gone not in cleaned
    own = "# Mine\n\n## License\n\nCC BY 4.0.\n\n## Citation\n\nCite my thesis.\n"
    assert remove(own) == own
    customized = readme.replace("## Citation", "My license notes.\n\n## Citation")
    customized += "My citation notes.\n"
    assert remove(customized) == customized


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
    """Use the script as the source of placeholder names."""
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
    for name in ("LICENSE", "CITATION.cff"):
        assert not (dst / name).exists()
    checked = subprocess.run(
        [ruff, "check", "."], cwd=dst, capture_output=True, text=True
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    formatted = subprocess.run(
        [ruff, "format", "--check", "."], cwd=dst, capture_output=True, text=True
    )
    assert formatted.returncode == 0, formatted.stdout + formatted.stderr


def test_rename_keeps_unrelated_files(tmp_path):
    write(tmp_path, f"src/{OLD_PACKAGE}/__init__.py", "")
    files = [
        write(tmp_path, rel, f"{OLD_NAME} {OLD_PACKAGE}")
        for rel in (
            "data/raw/input.json",
            "notes.md",
            "tests/local.py",
            "document/generated/one/hashes.json",
            "document/_variables.yml",
        )
    ]
    script = write(tmp_path, "scripts/rename_project.py", "")
    shutil.copy(SCRIPT, script)
    subprocess.run([sys.executable, script, "new-study"], check=True)
    assert all(p.read_text() == f"{OLD_NAME} {OLD_PACKAGE}" for p in files)


@pytest.mark.parametrize("name", ["analysis", "statistics", "numpy", "occupied"])
def test_conflicts_rejected_before_any_writes(tmp_path, name):
    write(tmp_path, f"src/{OLD_PACKAGE}/__init__.py", "")
    write(tmp_path, "src/occupied/custom.py", "")
    write(tmp_path, "notebooks/analysis.py", OLD_PACKAGE)
    write(tmp_path, "uv.lock", '[[package]]\nname = "numpy"\n')
    script = write(tmp_path, "scripts/rename_project.py", "")
    shutil.copy(SCRIPT, script)
    result = subprocess.run([sys.executable, script, name])
    assert result.returncode != 0
    assert (tmp_path / "notebooks/analysis.py").read_text() == OLD_PACKAGE
    assert (tmp_path / "src" / OLD_PACKAGE).is_dir()


def test_linked_template_file_never_overwritten(tmp_path):
    other = write(tmp_path, "outside.txt", OLD_PACKAGE)
    repo = tmp_path / "repo"
    write(repo, f"src/{OLD_PACKAGE}/__init__.py", "")
    try:
        (repo / "README.md").symlink_to(other)
    except OSError:
        pytest.skip("cannot create symlinks here")
    script = write(repo, "scripts/rename_project.py", "")
    shutil.copy(SCRIPT, script)
    assert subprocess.run([sys.executable, script, "weather-study"]).returncode != 0
    assert other.read_text() == OLD_PACKAGE


def test_rename_rolls_back_write_and_deletion(tmp_path, monkeypatch):
    old = tmp_path / "src" / OLD_PACKAGE
    old.mkdir(parents=True)
    first = write(tmp_path, "README.md", OLD_NAME)
    second = write(tmp_path, "LICENSE", "existing")

    def denied(*args):
        raise PermissionError("locked")

    monkeypatch.setattr(Path, "rename", denied)
    with pytest.raises(PermissionError, match="locked"):
        _names["apply_changes"](
            old, old.with_name("new"), {first: b"new", second: None}
        )
    assert old.exists() and first.read_text() == OLD_NAME
    assert second.read_text() == "existing"
