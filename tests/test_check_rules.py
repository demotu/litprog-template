import dataclasses

import pandas as pd
import pytest
import yaml
from conftest import write
from matplotlib.figure import Figure

from my_project.check import check_project, count_words, main, pre_render
from my_project.literate import Table, export, read_variables, variables_path
from my_project.settings import load_settings

INDEX = """\
---
title: Demo
abstract: |
  We measured {{< var one.n >}} sites.
---

Results [@knuth1984] for {{< var one.n >}} sites.

{{< include generated/one/tables/tbl_summary.qmd >}}

![Plot](generated/one/figures/fig_plot){#fig-plot}
"""


def append(settings, rel, text):
    path = settings.root / rel
    path.write_text(
        path.read_text(encoding="utf-8") + f"\n\n{text}\n", encoding="utf-8"
    )


def build(project, inputs=()):
    s = load_settings(project)
    write(project, "document/index.qmd", INDEX)
    fig = Figure()
    fig.add_subplot().plot([1, 2])
    df = pd.DataFrame({"site": ["a"], "mean": [1.0]})
    export(
        s.notebooks[0],
        {"n": "3"},
        tables={"summary": Table(df, "Summary.")},
        figures={"plot": fig},
        inputs=inputs,
        settings=s,
    )
    export(s.notebooks[1], {}, settings=s)
    return s


@pytest.fixture
def ok_project(project):
    return build(project)


@pytest.fixture
def ok_project_with_input(project):
    return build(project, inputs=["data/raw/x.csv"])


def errors(findings):
    return [f.message for f in findings if f.level == "error"]


def test_clean_project_passes(ok_project):
    assert check_project(ok_project) == []


@pytest.mark.parametrize(
    "snippet, expected",
    [
        ("{{< var one.missing >}}", "one.missing"),
        ("[@nokey]", "nokey"),
        ("{{< include generated/one/tables/tbl_gone.qmd >}}", "tbl_gone"),
        ("![x](generated/one/figures/fig_gone)", "fig_gone"),
        (": Again {#fig-plot}", "fig-plot"),
    ],
)
def test_errors_reported(ok_project, snippet, expected):
    append(ok_project, "document/index.qmd", snippet)
    assert any(expected in m for m in errors(check_project(ok_project)))


def test_outdated_is_error_unless_allowed(ok_project):
    nb = ok_project.notebooks[0]
    nb.write_text(nb.read_text() + "# edit\n")
    assert any("one" in m for m in errors(check_project(ok_project)))
    relaxed = check_project(ok_project, allow_stale=True)
    assert errors(relaxed) == []
    assert any("one" in f.message for f in relaxed)


def test_leftover_and_missing_groups(ok_project):
    path = variables_path(ok_project)
    v = read_variables(path)
    v["old"] = v.pop("two")
    path.write_text(yaml.safe_dump(v))
    messages = errors(check_project(ok_project))
    assert any("old" in m for m in messages) and any("two" in m for m in messages)


def test_inputs_warning_and_strict(ok_project_with_input):
    s = ok_project_with_input
    (s.root / "data/raw/x.csv").write_text("changed\n")
    findings = check_project(s)
    assert any(f.level == "warning" and "x.csv" in f.message for f in findings)
    assert any("x.csv" in m for m in errors(check_project(s, strict=True)))


def test_missing_input_is_a_warning(ok_project_with_input):
    s = ok_project_with_input
    (s.root / "data/raw/x.csv").unlink()
    findings = check_project(s)
    assert errors(findings) == []
    assert any("x.csv" in f.message for f in findings)


def test_limits_warn_only_when_set(ok_project):
    assert check_project(ok_project) == []
    limited = dataclasses.replace(
        ok_project, max_words=1, max_abstract_words=1, max_display_items=1
    )
    warnings = [f.message for f in check_project(limited) if f.level == "warning"]
    assert any("words" in m and "abstract" not in m for m in warnings)
    assert any("abstract" in m for m in warnings)
    assert any("display items" in m for m in warnings)


def test_count_words():
    text = (
        "---\ntitle: T\n---\nOne two <!-- three --> [@k] ![cap](x.png)\n\n"
        "```\ncode\n```\n{{< var a.b >}} four-five 9.6 $x^2$\n\n::: {#refs}\n:::\n"
    )
    assert count_words(text) == 4


def test_corrupt_variables_is_a_finding(ok_project):
    variables_path(ok_project).write_text("- not a mapping\n")
    assert any("_variables.yml" in m for m in errors(check_project(ok_project)))


def test_missing_document_is_a_finding(ok_project):
    (ok_project.document_dir / "index.qmd").unlink()
    assert any("index.qmd" in m for m in errors(check_project(ok_project)))


def test_pre_render_never_fails(ok_project, tmp_path, capsys):
    assert pre_render(ok_project.root) == 0
    assert capsys.readouterr().out == ""
    nb = ok_project.notebooks[0]
    nb.write_text(nb.read_text() + "# edit\n")
    assert pre_render(ok_project.root) == 0
    out = capsys.readouterr().out
    assert "one" in out and "two" not in out
    assert "uv run doc-compute --outdated" in out
    assert pre_render(tmp_path) == 0  # no pyproject.toml at all
    assert "skipped" in capsys.readouterr().out


def test_pre_render_with_corrupt_variables(ok_project, capsys):
    variables_path(ok_project).write_text("- not a mapping\n")
    assert pre_render(ok_project.root) == 0
    assert "skipped" in capsys.readouterr().out


def test_main_exit_codes(ok_project, monkeypatch, capsys):
    monkeypatch.chdir(ok_project.root)
    assert main([]) == 0
    assert "no problems found" in capsys.readouterr().out
    append(ok_project, "document/index.qmd", "[@nokey]")
    assert main([]) == 1
    assert "error:" in capsys.readouterr().out


def test_main_pre_render_flag(ok_project, monkeypatch):
    monkeypatch.chdir(ok_project.document_dir)
    append(ok_project, "document/index.qmd", "[@nokey]")
    assert main(["--pre-render"]) == 0


def test_main_summary_grammar(ok_project, monkeypatch, capsys):
    monkeypatch.chdir(ok_project.root)
    append(ok_project, "document/index.qmd", "[@nokey]")
    main([])
    assert "doc-check: 1 error, 0 warnings" in capsys.readouterr().out


def test_missing_group_reported_once(ok_project):
    append(ok_project, "document/index.qmd", "{{< var two.a >}} {{< var two.b >}}")
    path = variables_path(ok_project)
    v = read_variables(path)
    del v["two"]
    path.write_text(yaml.safe_dump(v))
    messages = [m for m in errors(check_project(ok_project)) if "two" in m]
    assert len(messages) == 1 and "uv run doc-compute two" in messages[0]


def test_custom_crossref_is_not_a_citation(ok_project):
    append(
        ok_project,
        "document/index.qmd",
        "::: {#sfig-maps}\nMaps.\n:::\n\nSee @sfig-maps.",
    )
    assert errors(check_project(ok_project)) == []


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda v: v.update(two=None),
        lambda v: v.update(two="TODO"),
        lambda v: v["one"].update(provenance="removed"),
        lambda v: v.update(zzz_old=1),
    ],
)
def test_malformed_groups_are_a_finding(ok_project, corrupt):
    path = variables_path(ok_project)
    v = read_variables(path)
    corrupt(v)
    path.write_text(yaml.safe_dump(v))
    assert any("_variables.yml" in m for m in errors(check_project(ok_project)))
