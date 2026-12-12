import runpy
import shutil
import subprocess
import sys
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
    assert run().returncode != 0


def test_this_test_survives_the_rename():
    """The rename rewrites every .py file, this one included."""
    text = Path(__file__).read_text(encoding="utf-8")
    assert OLD_PACKAGE not in text and OLD_NAME not in text
