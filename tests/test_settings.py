from pathlib import Path

import pytest
from conftest import write

from my_project.settings import (
    find_root,
    load_settings,
    normalize_package_name,
    notebook_name,
)


def test_load_settings_reads_tool_table(project):
    s = load_settings(project)
    assert s.root == project
    assert s.document_dir == project / "document"
    assert [p.name for p in s.notebooks] == ["one.py", "two.py"]
    assert s.package_dir == project / "src" / "demo"
    assert s.project_name == "demo"
    assert s.max_words is None


def test_defaults_without_tool_table(tmp_path):
    write(tmp_path, "pyproject.toml", '[project]\nname = "my-thing"\n')
    s = load_settings(tmp_path)
    assert s.notebooks == (
        tmp_path / "notebooks/analysis.py",
        tmp_path / "notebooks/supplementary.py",
    )
    assert s.package_dir == tmp_path / "src" / "my_thing"


def test_limits_are_read(project):
    text = (project / "pyproject.toml").read_text() + "max-words = 3000\n"
    (project / "pyproject.toml").write_text(text)
    assert load_settings(project).max_words == 3000


def test_find_root_walks_up(project):
    assert find_root(project / "document") == project


@pytest.mark.parametrize("name", ["Bad-Name", "provenance", "2nd", "signal", "random"])
def test_notebook_name_rejects(name):
    with pytest.raises(ValueError):
        notebook_name(Path(f"{name}.py"))


def test_notebook_name_accepts():
    assert notebook_name(Path("notebooks/chapter_2.py")) == "chapter_2"


def test_normalize_package_name():
    assert normalize_package_name("Sample_Project.Demo") == "sample-project-demo"


def test_load_settings_rejects_duplicate_notebook_names(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        '[project]\nname = "demo"\n[tool.doc-check]\n'
        'notebooks = ["notebooks/a/run.py", "notebooks/b/run.py"]\n',
    )
    with pytest.raises(ValueError, match="Duplicate notebook name"):
        load_settings(tmp_path)


@pytest.mark.parametrize(
    "line",
    [
        'notebooks = "notebooks/one.py"',
        'max-words = "3000"',
        "max-words = true",
        "max-words = -5",
        "document = 123",
    ],
)
def test_load_settings_validates_types(tmp_path, line):
    write(
        tmp_path,
        "pyproject.toml",
        f'[project]\nname = "demo"\n[tool.doc-check]\n{line}\n',
    )
    with pytest.raises(ValueError):
        load_settings(tmp_path)


def test_bad_tool_table(tmp_path):
    write(tmp_path, "pyproject.toml", "tool = 1")
    with pytest.raises(ValueError, match="tool"):
        load_settings(tmp_path)
