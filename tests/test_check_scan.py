from conftest import write

from my_project.check import (
    bibliography_keys,
    count_words,
    documents,
    expand_includes,
    find_citation_keys,
    find_crossref_keys,
    find_figure_paths,
    find_includes,
    find_labels,
    find_var_keys,
    flatten_keys,
    split_front_matter,
    strip_comments,
)
from my_project.settings import load_settings


def test_find_var_keys():
    text = "{{< var analysis.n_sites >}} {{<var a.b>}}"
    assert find_var_keys(text) == {"analysis.n_sites", "a.b"}


def test_find_citation_keys():
    text = "see [@knuth1984; @gentleman2007, p. 3], @fig-x, @tbl-y and a@b.com"
    assert find_citation_keys(text) == {"knuth1984", "gentleman2007"}


def test_citation_key_trailing_punctuation():
    assert find_citation_keys("As @knuth1984. said") == {"knuth1984"}


def test_comments_are_ignored():
    assert find_citation_keys(strip_comments("<!-- @ghost --> [@real]")) == {"real"}


def test_find_labels_and_figures():
    text = (
        "![Cap](generated/one/figures/fig_plot){#fig-plot}\n\n: T {#tbl-s}\n\n"
        "$$x$$ {#eq-m}\n![](https://x.org/a.png)"
    )
    assert find_labels(text) == ["fig-plot", "tbl-s", "eq-m"]
    assert find_figure_paths(text) == ["generated/one/figures/fig_plot"]


def test_split_front_matter():
    meta, body = split_front_matter("---\ntitle: X\nabstract: |\n  a b\n---\nBody\n")
    assert meta["title"] == "X" and body.strip() == "Body"
    assert split_front_matter("No front matter") == ({}, "No front matter")


def test_expand_includes_nested(tmp_path):
    write(tmp_path, "a.qmd", "A {{< include sub/b.qmd >}}")
    write(tmp_path, "sub/b.qmd", "B {{< include c.qmd >}}")
    write(tmp_path, "c.qmd", "C")
    write(tmp_path, "sub/c.qmd", "wrong")
    assert expand_includes((tmp_path / "a.qmd").read_text(), tmp_path) == "A B C"


def test_expand_includes_leaves_missing(tmp_path):
    text = "A {{< include gone.qmd >}}"
    assert expand_includes(text, tmp_path) == text


def test_flatten_keys():
    variables = {"one": {"n": "3", "stats": {"mean": "9"}, "provenance": {"x": "y"}}}
    assert {"one.n", "one.stats.mean"} <= flatten_keys(variables)


def test_bibliography_keys(tmp_path):
    text = "@article{knuth1984,\n title={x}}\n@misc{ key2 ,\n}\n@comment{x,}\n"
    bib = write(tmp_path, "r.bib", text)
    assert bibliography_keys([bib]) == {"knuth1984", "key2"}


def test_documents_follow_render_list(project):
    write(project, "document/index.qmd", "x")
    write(project, "document/other.qmd", "y")
    assert [p.name for p in documents(load_settings(project))] == ["index.qmd"]


def test_documents_without_render_list(project):
    write(project, "document/_quarto.yml", "project:\n  type: default\n")
    write(project, "document/b.qmd", "x")
    write(project, "document/a.qmd", "y")
    write(project, "document/generated/one/tables/tbl_x.qmd", "z")
    assert [p.name for p in documents(load_settings(project))] == ["a.qmd", "b.qmd"]


def test_documents_of_a_book(project):
    write(
        project,
        "document/_quarto.yml",
        "project:\n  type: book\nbook:\n  chapters:\n    - index.qmd\n"
        "    - part: Results\n      chapters: [ch1.qmd, ch2.qmd]\n"
        "  appendices: [app.qmd]\n",
    )
    names = [p.name for p in documents(load_settings(project))]
    assert names == ["index.qmd", "ch1.qmd", "ch2.qmd", "app.qmd"]


def test_labels_ignore_values_in_quotes():
    text = '[a]{style="color: #c0392b"} [b]{style="color: #c0392b"} [c]{#real .x}'
    assert find_labels(text) == ["real"]


def test_quoted_shortcode_arguments():
    assert find_includes('{{< include "a b.qmd" >}}') == ["a b.qmd"]
    assert find_var_keys('{{< var "x.y" >}}') == {"x.y"}


def test_escaped_shortcodes_are_ignored():
    assert find_var_keys("{{{< var x.y >}}}") == set()
    assert find_includes("{{{< include a.qmd >}}}") == []


def test_escaped_at_is_not_a_citation():
    assert find_citation_keys(r"\@notacite and [@real]") == {"real"}


def test_indented_code_fences_are_code():
    assert (
        find_citation_keys("1. Item\n\n   ```python\n   @property\n   ```\n") == set()
    )


def test_figure_path_with_spaces():
    assert find_figure_paths("![](<my fig.png>)") == ["my fig.png"]


def test_builtin_crossref_types_are_not_citations():
    text = "@def-mean @exm-one @lem-a @nte-tip @wrn-x @sol-1 @rem-z"
    assert find_citation_keys(text) == set()


def test_crlf_code_fences_and_refs_are_stripped():
    text = (
        "One two.\r\n\r\n```python\r\n@decorator\r\ndef f(): pass\r\n```\r\n\r\n"
        "::: {#refs}\r\nIgnored ref\r\n:::\r\n"
    )
    assert find_citation_keys(text) == set()
    assert count_words(text) == 2


def test_bom_in_bib_and_front_matter(tmp_path):
    bib = tmp_path / "refs.bib"
    bib.write_bytes(b"\xef\xbb\xbf@article{first2020,\n title={A}\n}\n")
    assert bibliography_keys([bib]) == {"first2020"}
    meta, body = split_front_matter("\ufeff---\ntitle: BOM\n...\nBody\n")
    assert meta == {"title": "BOM"} and body.strip() == "Body"


def test_csl_json_and_yaml_bibliographies(tmp_path):
    j = write(tmp_path, "refs.json", '[{"id": "knuth1984"}, {"id": "smith2020"}]')
    y = write(tmp_path, "refs.yml", "references:\n  - id: jones2021\n")
    assert bibliography_keys([j, y]) == {"knuth1984", "smith2020", "jones2021"}


def test_math_style_and_numbered_examples_ignored():
    text = (
        "$$a @b { #fake }$$ <style>p { color: #abc; }</style>\n\n"
        "(@ex1) First example.\n\nSee (@ex1) and @fig-one and [@real].\n"
    )
    assert find_citation_keys(text) == {"real"}
    assert find_crossref_keys(text) == {"fig-one"}
    assert find_labels(text) == []


def test_expand_includes_cycles_and_root_relative(tmp_path):
    write(tmp_path, "a.qmd", "A {{< include /sub/b.qmd >}}")
    write(tmp_path, "sub/b.qmd", "B {{< include /a.qmd >}}")
    cycles: list[str] = []
    expanded = expand_includes(
        (tmp_path / "a.qmd").read_text(),
        tmp_path,
        doc_dir=tmp_path,
        _stack=frozenset({(tmp_path / "a.qmd").resolve()}),
        cycles=cycles,
    )
    assert expanded == "A B "
    assert cycles == ["/a.qmd"]


def test_documents_handles_null_appendices_and_exclusions(project):
    write(
        project,
        "document/_quarto.yml",
        "project:\n  type: book\nbook:\n  chapters: [index.qmd]\n  appendices:\n",
    )
    assert [p.name for p in documents(load_settings(project))] == ["index.qmd"]

    write(
        project,
        "document/_quarto.yml",
        'project:\n  render: ["!draft.qmd", "!wip/"]\n',
    )
    write(project, "document/index.qmd", "x")
    write(project, "document/draft.qmd", "y")
    write(project, "document/wip/notes.qmd", "z")
    assert [p.name for p in documents(load_settings(project))] == ["index.qmd"]


def test_documents_of_a_listed_folder(project):
    write(project, "document/_quarto.yml", "project:\n  render: [index.qmd, parts/]\n")
    write(project, "document/index.qmd", "x")
    write(project, "document/parts/b.qmd", "x")
    write(project, "document/parts/deep/a.qmd", "x")
    write(project, "document/parts/_draft.qmd", "x")
    names = [p.name for p in documents(load_settings(project))]
    assert names == ["index.qmd", "b.qmd", "a.qmd"]
