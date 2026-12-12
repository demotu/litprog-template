import pytest

from my_project.compute import (
    ComputeError,
    main,
    run_notebooks,
    select_notebooks,
)
from my_project.literate import export
from my_project.settings import load_settings


def test_select_by_name(project):
    s = load_settings(project)
    assert select_notebooks(s, ["two"]) == [s.notebooks[1]]
    with pytest.raises(ValueError, match="one, two"):
        select_notebooks(s, ["three"])


def test_select_keeps_configured_order(project):
    s = load_settings(project)
    assert select_notebooks(s, ["two", "one"]) == list(s.notebooks)


def test_select_outdated_only(project):
    s = load_settings(project)
    export(s.notebooks[0], {"n": "1"}, settings=s)
    assert select_notebooks(s, outdated_only=True) == [s.notebooks[1]]


def test_run_stops_at_failure(project):
    s = load_settings(project)
    s.notebooks[1].write_text("raise SystemExit(1)\n")
    with pytest.raises(ComputeError, match="two"):
        run_notebooks(s, s.notebooks)
    assert s.notebooks[0].with_suffix(".ran").exists()


def test_main_from_subfolder(project, monkeypatch):
    monkeypatch.chdir(project / "document")
    assert main([]) == 0
    notebooks = load_settings(project).notebooks
    assert all(nb.with_suffix(".ran").exists() for nb in notebooks)


def test_main_unknown_name_exit_code(project, monkeypatch):
    monkeypatch.chdir(project)
    assert main(["nope"]) == 2


def test_main_failure_exit_code(project, monkeypatch):
    monkeypatch.chdir(project)
    (project / "notebooks/one.py").write_text("raise SystemExit(3)\n")
    assert main([]) == 1


def test_main_nothing_outdated(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    s = load_settings(project)
    for nb in s.notebooks:
        export(nb, {}, settings=s)
    assert main(["--outdated"]) == 0
    assert "Nothing to compute" in capsys.readouterr().out


def test_select_outdated_detects_changed_input(project):
    s = load_settings(project)
    export(s.notebooks[0], {"n": "1"}, inputs=["data/raw/x.csv"], settings=s)
    export(s.notebooks[1], {"n": "2"}, settings=s)
    assert select_notebooks(s, outdated_only=True) == []
    (project / "data/raw/x.csv").write_text("changed\n")
    assert select_notebooks(s, outdated_only=True) == [s.notebooks[0]]


def test_main_missing_notebook_exit_code(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    (project / "notebooks/two.py").unlink()
    assert main(["--outdated"]) == 2
    assert "not found" in capsys.readouterr().err
