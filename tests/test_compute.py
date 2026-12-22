import pytest
from conftest import publish, write

from my_project.compute import (
    ComputeError,
    main,
    run_notebooks,
    select_notebooks,
)
from my_project.literate import (
    export,
    read_variables,
    stale_reasons,
    variables_path,
)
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
    publish(s.notebooks[0], {"n": "1"}, settings=s)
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
        publish(nb, {}, settings=s)
    assert main(["--outdated"]) == 0
    assert "Nothing to compute" in capsys.readouterr().out


def test_select_outdated_ignores_changed_input(project):
    s = load_settings(project)
    publish(s.notebooks[0], {"n": "1"}, inputs=["data/raw/x.csv"], settings=s)
    publish(s.notebooks[1], {"n": "2"}, settings=s)
    assert select_notebooks(s, outdated_only=True) == []
    (project / "data/raw/x.csv").write_text("changed\n")
    assert select_notebooks(s, outdated_only=True) == []


def test_main_missing_notebook_exit_code(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    (project / "notebooks/two.py").unlink()
    assert main(["--outdated"]) == 2
    assert "not found" in capsys.readouterr().err


# A notebook that publishes; EDIT is code that runs before it does.
EXPORTING = """\
from pathlib import Path

from my_project.literate import export

root = Path(__file__).parents[1]
EDIT
export(__file__, {"n": "1"}, inputs=["data/raw/x.csv"])
"""


def test_doc_compute_outputs_are_fresh(project):
    s = load_settings(project)
    s.notebooks[0].write_text(EXPORTING.replace("EDIT", ""))
    run_notebooks(s, s.notebooks[:1])
    variables = read_variables(variables_path(s))
    assert stale_reasons(s.notebooks[0], s, variables) == []


def test_code_changed_during_the_run_leaves_outputs_outdated(project):
    s = load_settings(project)
    edit = '(root / "src/demo/analysis.py").write_text("value = 2")'
    s.notebooks[0].write_text(EXPORTING.replace("EDIT", edit))
    run_notebooks(s, s.notebooks[:1])
    variables = read_variables(variables_path(s))
    assert stale_reasons(s.notebooks[0], s, variables) == ["code"]


def test_outdated_reruns_interactive_and_altered_outputs(project):
    s = load_settings(project)
    one, two = s.notebooks
    export(one, {"n": "1"}, settings=s)
    publish(two, {"n": "2"}, settings=s)
    assert select_notebooks(s, outdated_only=True) == [one]
    publish(one, {"n": "1"}, settings=s)
    assert select_notebooks(s, outdated_only=True) == []
    write(project, "document/generated/two/tables/tbl_mine.qmd", "x\n")
    assert select_notebooks(s, outdated_only=True) == [two]


@pytest.mark.parametrize(
    "body",
    [
        "pass",
        'export(__file__, {"n": 2})\nraise RuntimeError("after export")',
        "export(__file__, {})\nexport(__file__, {})",
        'export("notebooks/two.py", {})',
    ],
)
def test_failed_publication_does_not_replace_previous(project, monkeypatch, body):
    monkeypatch.chdir(project)
    s = load_settings(project)
    one, two = s.notebooks
    publish(one, {"n": "old"}, settings=s)
    publish(two, {"n": "other"}, settings=s)

    def snapshot():
        return {p: p.read_bytes() for p in s.document_dir.rglob("*") if p.is_file()}

    before = snapshot()
    imports = "from my_project.literate import export\n"
    one.write_text(imports + body + "\n")
    assert main(["one"]) == 1
    assert snapshot() == before
    assert select_notebooks(s, outdated_only=True) == [one]


def test_identical_publication_can_repeat(project):
    s = load_settings(project)
    run_notebooks(s, s.notebooks)
    before = variables_path(s).read_bytes()
    run_notebooks(s, s.notebooks)
    assert variables_path(s).read_bytes() == before
    assert select_notebooks(s, outdated_only=True) == []
