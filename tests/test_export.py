import pandas as pd
import pytest
from matplotlib.figure import Figure

from my_project.literate import (
    Table,
    export,
    read_variables,
    variables_path,
)
from my_project.settings import load_settings


@pytest.fixture
def s(project):
    return load_settings(project)


@pytest.fixture
def one(s):
    return s.notebooks[0]


@pytest.fixture
def df():
    return pd.DataFrame({"site": ["a", "b"], "mean": [1.0, 2.0]})


@pytest.fixture
def fig():
    figure = Figure()
    figure.add_subplot().plot([1, 2])
    return figure


def test_export_writes_group_and_files(s, one, df, fig):
    out = export(
        one,
        {"n": "3", "stats": {"mean": "9.6"}},
        tables={"summary": Table(df, "Cap.")},
        figures={"plot": fig},
        settings=s,
    )
    v = read_variables(variables_path(s))
    assert v["one"]["n"] == "3" and v["one"]["stats"]["mean"] == "9.6"
    assert v["one"]["provenance"]["notebook"] == "notebooks/one.py"
    assert out == s.document_dir / "generated" / "one"
    assert (out / "tables/tbl_summary.qmd").exists()
    assert all((out / f"figures/fig_plot.{e}").exists() for e in ("svg", "pdf", "png"))


def test_export_keeps_other_groups(s, one):
    export(one, {"n": "1"}, settings=s)
    export(s.notebooks[1], {"m": "2"}, settings=s)
    export(one, {"n": "5"}, settings=s)
    v = read_variables(variables_path(s))
    assert list(v) == ["one", "two"]
    assert v["two"]["m"] == "2" and v["one"]["n"] == "5"


def test_export_clears_own_folder_only(s, one, df):
    export(one, {}, tables={"old": Table(df, "Old.")}, settings=s)
    export(s.notebooks[1], {}, tables={"keep": Table(df, "Keep.")}, settings=s)
    export(one, {}, tables={"new": Table(df, "New.")}, settings=s)
    gen = s.document_dir / "generated"
    assert not (gen / "one/tables/tbl_old.qmd").exists()
    assert (gen / "one/tables/tbl_new.qmd").exists()
    assert (gen / "two/tables/tbl_keep.qmd").exists()


@pytest.mark.parametrize(
    "bad",
    [{"Bad-Key": "x"}, {"x": 1.5}, {"x": True}, {"provenance": "x"}, {"g": {"Y": "1"}}],
)
def test_export_validates(s, one, bad):
    with pytest.raises((ValueError, TypeError)):
        export(one, bad, settings=s)
    assert not variables_path(s).exists()


def test_export_from_other_cwd(project, one, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    export(one, {"n": "1"})
    assert variables_path(load_settings(project)).exists()


def test_corrupt_variables_file_raises_clear_error(s, one):
    variables_path(s).parent.mkdir(exist_ok=True)
    variables_path(s).write_text("- just\n- a list\n")
    with pytest.raises(ValueError, match="doc-compute"):
        export(one, {"n": "1"}, settings=s)


def test_unicode_values_round_trip(s, one):
    export(one, {"city": "São Paulo"}, settings=s)
    assert read_variables(variables_path(s))["one"]["city"] == "São Paulo"
    assert "São Paulo" in variables_path(s).read_text(encoding="utf-8")


def test_export_records_inputs_relative_to_root(s, one):
    export(one, {}, inputs=["data/raw/x.csv"], settings=s)
    prov = read_variables(variables_path(s))["one"]["provenance"]
    assert list(prov["inputs"]) == ["data/raw/x.csv"]


def test_malformed_group_stops_export_clearly(s, one):
    export(one, {"n": "1"}, settings=s)
    path = variables_path(s)
    path.write_text(path.read_text() + "zzz_old: 1\n")
    with pytest.raises(ValueError, match="doc-compute"):
        export(one, {"n": "2"}, settings=s)


def test_input_outside_the_project(s, one, tmp_path):
    outside = tmp_path / "ext" / "data.csv"
    outside.parent.mkdir()
    outside.write_text("a\n1\n")
    export(one, {}, inputs=[outside], settings=s)
    prov = read_variables(variables_path(s))["one"]["provenance"]
    assert list(prov["inputs"]) == [outside.resolve().as_posix()]


def test_input_through_a_symlinked_folder(s, one, tmp_path):
    target = tmp_path / "shared"
    target.mkdir()
    (target / "data.csv").write_text("a\n1\n")
    try:
        (s.root / "data" / "linked").symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("cannot create symlinks here")
    export(one, {}, inputs=["data/linked/data.csv"], settings=s)
    prov = read_variables(variables_path(s))["one"]["provenance"]
    assert list(prov["inputs"]) == ["data/linked/data.csv"]


def test_export_preserves_previous_outputs_on_failure(s, one, df):
    export(one, {"n": "1"}, tables={"keep": Table(df, "Keep.")}, settings=s)
    tbl = s.document_dir / "generated" / "one" / "tables" / "tbl_keep.qmd"
    assert tbl.exists()
    with pytest.raises(AttributeError):
        export(one, {"n": "2"}, tables={"bad": Table("not-a-df", "Bad.")}, settings=s)
    assert tbl.exists()
    assert read_variables(variables_path(s))["one"]["n"] == "1"


def test_input_through_symlinked_root_and_linked_data(s, one, tmp_path):
    target = tmp_path / "shared_data"
    target.mkdir()
    (target / "data.csv").write_text("a\n1\n")
    root_link = tmp_path / "root_link"
    try:
        root_link.symlink_to(s.root, target_is_directory=True)
        (s.root / "data" / "linked").symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("cannot create symlinks here")
    export(one, {}, inputs=[root_link / "data" / "linked" / "data.csv"], settings=s)
    prov = read_variables(variables_path(s))["one"]["provenance"]
    assert list(prov["inputs"]) == ["data/linked/data.csv"]


@pytest.mark.parametrize("with_tables", [True, False])
def test_yaml_replace_failure_restores_outputs(s, one, df, monkeypatch, with_tables):
    import os

    out = export(one, {"n": 1}, tables={"old": Table(df, "Old.")}, settings=s)
    old_yaml = variables_path(s).read_bytes()
    old_table = (out / "tables/tbl_old.qmd").read_bytes()

    def denied(src, dst):
        assert dst == variables_path(s)
        raise PermissionError("locked")

    monkeypatch.setattr(os, "replace", denied)
    tables = {"new": Table(df, "New.")} if with_tables else {}
    with pytest.raises(PermissionError):
        export(one, {"n": 2}, tables=tables, settings=s)
    assert variables_path(s).read_bytes() == old_yaml
    assert (out / "tables/tbl_old.qmd").read_bytes() == old_table
    assert not (out / "tables/tbl_new.qmd").exists()


def _parallel_export(notebook, barrier):
    barrier.wait(timeout=30)
    export(notebook, {"value": notebook.stem})


def test_two_processes_publish_together(s):
    import multiprocessing

    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(2)
    workers = [
        ctx.Process(target=_parallel_export, args=(nb, barrier)) for nb in s.notebooks
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=60)
        assert worker.exitcode == 0
    groups = read_variables(variables_path(s))
    assert {k: g["value"] for k, g in groups.items()} == {"one": "one", "two": "two"}


@pytest.mark.parametrize("inputs", ["{1: abc}", "{data: 123}", "{data: abc}"])
def test_malformed_input_records(s, inputs):
    variables_path(s).write_text(f"one: {{provenance: {{inputs: {inputs}}}}}")
    with pytest.raises(ValueError, match="doc-compute"):
        read_variables(variables_path(s))


def test_text_that_looks_like_a_number_is_quoted(s, one):
    """Quarto (YAML 1.2) would print an unquoted 1e-05 as 1.0e-5."""
    export(one, {"p": "1e-05", "g": {"o": "0o17"}, "n": 3}, settings=s)
    text = variables_path(s).read_text(encoding="utf-8")
    assert "p: '1e-05'" in text and "o: '0o17'" in text and "n: 3" in text
    group = read_variables(variables_path(s))["one"]
    assert group["p"] == "1e-05" and group["n"] == 3


@pytest.mark.parametrize("sign", [-1, 1])
def test_integer_variable_precision_boundary(s, one, sign):
    small = sign * (2**53 - 1)
    big = sign * 2**53
    export(one, {"small": small, "nested": {"big": big}}, settings=s)
    group = read_variables(variables_path(s))["one"]
    assert group["small"] == small
    assert group["nested"]["big"] == str(big)
