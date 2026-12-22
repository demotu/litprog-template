import dataclasses

import pandas as pd
import pytest
import yaml
from conftest import LOCK_TEXT, publish, write
from matplotlib.figure import Figure

from my_project.check import (
    check_project,
    count_words,
    main,
    pre_render,
)
from my_project.literate import (
    Table,
    export,
    read_variables,
    variables_path,
)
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
    publish(
        s.notebooks[0],
        {"n": "3"},
        tables={"summary": Table(df, "Summary.")},
        figures={"plot": fig},
        inputs=inputs,
        settings=s,
    )
    publish(s.notebooks[1], {}, settings=s)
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
        ("See @sec-gone.", "sec-gone"),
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
    append(ok_project, "document/_quarto.yml", "crossref: {custom: [{key: sfig}]}")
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


def test_broken_crossref_reported(ok_project):
    append(ok_project, "document/index.qmd", "See @tbl-typo and @fig-gone.")
    msgs = errors(check_project(ok_project))
    assert any("tbl-typo" in m for m in msgs)
    assert any("fig-gone" in m for m in msgs)


def test_circular_include_reported_clearly(ok_project):
    write(ok_project.root, "document/a.qmd", "{{< include b.qmd >}}")
    write(ok_project.root, "document/b.qmd", "{{< include a.qmd >}}")
    append(ok_project, "document/index.qmd", "{{< include a.qmd >}}")
    msgs = errors(check_project(ok_project))
    assert any("circular include" in m for m in msgs)
    assert not any("not found" in m for m in msgs)


def test_front_matter_validation_and_non_prose_fields(ok_project):
    write(
        ok_project.root,
        "document/index.qmd",
        '---\ntitle: Demo\ntwitter: "@myhandle"\nabstract: See [@knuth1984].\n---\n'
        "Body text.\n",
    )
    assert errors(check_project(ok_project)) == []

    write(ok_project.root, "document/index.qmd", "---\ntitle: [unclosed\n---\nBody.\n")
    assert any("YAML front matter" in m for m in errors(check_project(ok_project)))


def test_missing_configured_figure_format_reported(ok_project):
    write(
        ok_project.root,
        "document/_quarto.yml",
        "project:\n  type: default\n  render: [index.qmd]\n"
        "bibliography: references.bib\n"
        "format:\n  typst:\n    default-image-extension: svg\n"
        "  docx:\n    default-image-extension: png\n",
    )
    (ok_project.document_dir / "generated/one/figures/fig_plot.png").unlink()
    msgs = errors(check_project(ok_project))
    assert any(".png" in m and "fig_plot" in m for m in msgs)


def test_book_checks_labels_crossrefs_and_limits_across_chapters(project):
    s = build(project)
    write(
        project,
        "document/_quarto.yml",
        "project:\n  type: book\nbook:\n  chapters: [index.qmd, chapters/ch1.qmd]\n"
        "bibliography: references.bib\n",
    )
    write(
        project,
        "document/index.qmd",
        "---\ntitle: Preface\n---\n\nSee @sfig-map.\n",
    )
    write(
        project,
        "document/chapters/ch1.qmd",
        "---\ntitle: Chapter 1\n---\n\n"
        "One two three four.\n\n"
        "::: {#sfig-map}\nMap.\n:::\n\n"
        "{{< include ../generated/one/tables/tbl_summary.qmd >}}\n\n"
        "![Plot](/generated/one/figures/fig_plot){#fig-plot}\n",
    )
    append(s, "document/_quarto.yml", "crossref: {custom: [{key: sfig}]}")
    assert errors(check_project(s)) == []

    # Book-wide limits aggregate across chapters while excluding ../generated tables.
    limited = dataclasses.replace(s, max_words=5, max_display_items=1)
    warnings = [f.message for f in check_project(limited) if f.level == "warning"]
    assert any("across the book" in m and "words" in m for m in warnings)
    assert any("display items" in m and "across the book" in m for m in warnings)

    # Duplicate label across chapters is an error.
    append(
        s, "document/index.qmd", "![Again](generated/one/figures/fig_plot){#fig-plot}"
    )
    assert any(
        "fig-plot" in m and "across the book" in m for m in errors(check_project(s))
    )


def test_pre_render_ignores_changed_input_and_survives_missing_nb(
    ok_project_with_input, capsys
):
    s = ok_project_with_input
    (s.root / "data/raw/x.csv").write_text("changed\n")
    assert pre_render(s.root) == 0
    out = capsys.readouterr().out
    assert out == ""

    s.notebooks[0].unlink()
    assert pre_render(s.root) == 0
    out = capsys.readouterr().out
    assert "one" in out and "do not exist" in out


def test_custom_document_and_package_paths_in_messages(tmp_path):
    write(
        tmp_path,
        "pyproject.toml",
        '[project]\nname = "demo"\n[tool.doc-check]\n'
        'document = "paper"\nnotebooks = ["notebooks/one.py"]\npackage = "lib/demo"\n',
    )
    write(tmp_path, "uv.lock", LOCK_TEXT)
    write(tmp_path, "lib/demo/__init__.py", "")
    write(tmp_path, "notebooks/one.py", "x = 1\n")
    write(tmp_path, "paper/_variables.yml", "- corrupt\n")
    write(tmp_path, "paper/index.qmd", "Hello.\n")
    msgs = errors(check_project(load_settings(tmp_path)))
    assert any("paper/_variables.yml" in m for m in msgs)


def test_citations_and_capitalized_references(ok_project):
    append(
        ok_project,
        "document/index.qmd",
        "@Fig-plot and @Tbl-summary. [@Álvarez2020].\n\n"
        "Costs went from $10 [@missing] to $20.\n\n"
        "# Background {#background}\n\nSee [@background].",
    )
    messages = errors(check_project(ok_project))
    assert len(messages) == 3
    for key in ("Álvarez2020", "missing", "background"):
        assert any(f"citation @{key} " in m for m in messages)


def test_inline_csl_references(ok_project):
    s = ok_project
    append(s, "document/_quarto.yml", "references: [{id: shared, type: book}]")
    write(
        s.root,
        "document/index.qmd",
        "---\nreferences: [{id: local, type: book}]\n---\n[@local; @shared].",
    )
    assert errors(check_project(s)) == []


def test_reference_image_missing(ok_project):
    append(
        ok_project,
        "document/index.qmd",
        "![Image][My Photo]\n\n[my photo]: <missing image.png>",
    )
    assert any("missing image.png" in m for m in errors(check_project(ok_project)))


def test_hash_each_input_once_only_in_full_check(project, monkeypatch):
    from my_project import check, literate

    s = build(project, ["data/raw/x.csv"])
    publish(s.notebooks[1], {}, inputs=["data/raw/x.csv"], settings=s)
    calls = []
    original = literate.file_hash

    def track(path):
        if path.suffix == ".csv":
            calls.append(path)
        return original(path)

    monkeypatch.setattr(literate, "file_hash", track)
    monkeypatch.setattr(check, "file_hash", track)
    assert pre_render(s.root) == 0
    assert calls == []
    assert check_project(s) == []
    assert calls == [s.root / "data/raw/x.csv"]


def test_legacy_output_encoding(ok_project, monkeypatch):
    import io
    import sys

    append(ok_project, "document/index.qmd", "See [@東京].")
    monkeypatch.chdir(ok_project.root)
    buf = io.BytesIO()
    out = io.TextIOWrapper(buf, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", out)
    assert main([]) == 1
    out.flush()
    assert b"1 error" in buf.getvalue()


def test_edited_value_is_an_error(ok_project):
    path = variables_path(ok_project)
    path.write_text(path.read_text().replace("n: '3'", "n: '99'"))
    for allow_stale in (False, True):
        messages = errors(check_project(ok_project, allow_stale=allow_stale))
        assert len(messages) == 1
        assert "_variables.yml" in messages[0]
        assert "uv run doc-compute one" in messages[0]


def test_edited_added_and_deleted_files_are_errors(ok_project, capsys):
    folder = ok_project.document_dir / "generated/one"
    table = folder / "tables/tbl_summary.qmd"
    table.write_text(table.read_text().replace("1.0", "5.5"))
    (folder / "figures/fig_plot.pdf").unlink()
    (folder / "tables/tbl_extra.qmd").write_text("mine\n")
    (folder / "tables/.DS_Store").write_text("system file\n")
    (message,) = errors(check_project(ok_project))
    for name in ("tbl_summary.qmd", "fig_plot.pdf", "tbl_extra.qmd"):
        assert name in message
    assert ".DS_Store" not in message and "values" not in message
    assert pre_render(ok_project.root) == 0
    assert "outputs of one were changed by hand" in capsys.readouterr().out


@pytest.mark.parametrize("text", [None, "[]", "{", '{"values": "x", "files": 3}'])
def test_missing_or_invalid_manifest_is_an_error(ok_project, text):
    manifest = ok_project.document_dir / "generated/one/hashes.json"
    manifest.unlink()
    if text is not None:
        manifest.write_text(text)
    assert any("hashes.json" in m for m in errors(check_project(ok_project)))


def test_interactive_outputs_are_not_fresh(ok_project, capsys):
    export(ok_project.notebooks[1], {"n": "1"}, settings=ok_project)
    (message,) = errors(check_project(ok_project))
    assert "interactive" in message and "uv run doc-compute two" in message
    assert errors(check_project(ok_project, allow_stale=True)) == []
    capsys.readouterr()
    assert pre_render(ok_project.root) == 0
    assert "interactive" in capsys.readouterr().out


def test_figure_attributes_with_a_variable_or_wrapped(ok_project):
    append(
        ok_project,
        "document/index.qmd",
        "See @fig-alt, @fig-wrap and @sec-end.\n\n"
        "![A](generated/one/figures/fig_plot)"
        '{#fig-alt fig-alt="{{< var one.n >}} sites"}\n\n'
        "![B](generated/one/figures/fig_plot){#fig-wrap\n"
        'fig-alt="wrapped"}\n\n## End {#sec-end}',
    )
    assert check_project(ok_project) == []


def test_mixed_outputs_rejected_and_selected(ok_project, tmp_path, capsys):
    from my_project.compute import select_notebooks

    s = ok_project
    nb = s.notebooks[1]
    old = s.document_dir / "generated/two"
    old.rename(tmp_path / "old")
    nb.write_text(nb.read_text() + "# change the table only\n")
    publish(nb, {}, tables={"new": Table(pd.DataFrame({"x": [1]}), "New.")}, settings=s)
    old.rename(tmp_path / "current")
    (tmp_path / "old").rename(old)
    assert any("provenance" in m for m in errors(check_project(s, strict=True)))
    assert select_notebooks(s, outdated_only=True) == [nb]
    pre_render(s.root)
    assert "changed by hand" in capsys.readouterr().out


def test_orphaned_outputs_and_hidden_backups(ok_project, capsys):
    s = ok_project
    write(s.document_dir, "generated/.one.bak/old.txt", "backup")
    write(s.document_dir, "images/photo.png", "outside")
    assert not check_project(s)
    write(s.document_dir, "generated/old/tables/tbl_old.qmd", "obsolete")
    append(s, "document/index.qmd", "{{< include generated/old/tables/tbl_old.qmd >}}")
    assert any("generated/old" in m for m in errors(check_project(s)))
    pre_render(s.root)
    assert "generated/old" in capsys.readouterr().out


def test_citations_in_variables(ok_project):
    s = ok_project
    publish(
        s.notebooks[1],
        {
            "good": "See @fig-plot and [@knuth1984].",
            "bad": "See @fig-missing and [@absent].",
            "literal": r"\@fig-escaped",
        },
        settings=s,
    )
    append(s, "document/index.qmd", "{{< var two.good >}} {{< var two.literal >}}")
    assert check_project(s) == []
    append(s, "document/index.qmd", "{{< var two.bad >}}")
    messages = errors(check_project(s))
    assert len(messages) == 2
    assert any("@fig-missing" in m for m in messages)
    assert any("@absent" in m for m in messages)
