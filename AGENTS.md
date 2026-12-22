# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Copilot, Posit Assistant
and others) working in this repository. Humans: see README.md.

This is a literate-programming project: **marimo notebooks compute every
number, table and figure and write them to files; Quarto only typesets them.**

## Project layout

- `notebooks/*.py`: marimo notebooks (plain Python files). Each one ends with
  a single `export(...)` call that publishes its results. The notebooks that
  publish are listed in `pyproject.toml` under `[tool.doc-check] notebooks`.
- `src/my_project/`: reusable, tested code. `literate.py` (export, `fmt`,
  `Table`), `compute.py` (`doc-compute`), `check.py` (`doc-check`),
  `settings.py`, `paths.py`; the rest is analysis code (`analysis.py`,
  `plots.py`).
- `tests/`: pytest tests for `src/`.
- `document/`: the Quarto project. `_quarto.yml`, the `.qmd` documents,
  `references.bib`, `reference.docx` (Word styles), `_freshness.ts` (the
  pre-render hook runs `uv run --no-sync --quiet doc-check --pre-render`
  and skips the check if uv or the environment is unavailable).
- `document/_variables.yml` and `document/generated/`: written by the
  notebooks. Committed, never edited by hand.
- `document/_build/`: rendered PDF, Word and HTML. Not committed.
- `data/raw/`: input data. Read-only.

## Commands

Run from the project root. They work the same on macOS, Linux and Windows and
need no editor.

| Task | Command |
|---|---|
| Install or update the environment | `uv sync` |
| Run every notebook (rewrite outputs) | `uv run doc-compute` |
| Run one notebook | `uv run doc-compute <name>` |
| Run only outdated notebooks | `uv run doc-compute --outdated` |
| Render PDF, Word and HTML | `uv run quarto render document` |
| Check the document against the outputs | `uv run doc-check` |
| Tests | `uv run pytest` |
| Lint and format | `uv run ruff check --fix`, `uv run ruff format` |
| Check notebooks | `uv run marimo check notebooks` |
| Add a dependency | `uv add <package>` (tools: `uv add --dev <package>`) |

`uv run marimo edit notebooks` and `uv run quarto preview document` start
interactive servers for humans; don't run them unless asked.

## Rules

1. **No code in `.qmd` files.** Documents never execute Python. Results reach
   them only through the notebooks' outputs.
2. **Numbers only through variables.** Never type a computed result into a
   document. Use `{{< var <notebook>.<key> >}}`, in the body, captions or the
   YAML abstract.
3. **Never edit generated files** (`document/_variables.yml`,
   `document/generated/`). Change the notebook or the code and run
   `uv run doc-compute <name>`. `doc-check` detects hand edits, and accepts
   only outputs written by `doc-compute` (not by a marimo session or
   `python notebooks/<name>.py`).
4. **To add a value:** add a key to the `variables` dict passed to `export`
   in the notebook's last cell. Values are the text to print, made with
   `fmt(x, decimals)` (or a string, or an int; never a float or bool). Keys are
   lowercase identifiers. Then run the notebook and use
   `{{< var <notebook>.<key> >}}`.
5. **To add a table:** pass `tables={"<key>": Table(df, "Caption.")}` to
   `export`; include it with
   `{{< include generated/<notebook>/tables/tbl_<key>.qmd >}}` and cite it as
   `@tbl-<key>`. Labels in the DataFrame's index are refused: `reset_index()`.
6. **To add a figure:** write a function in `src/my_project/plots.py` that
   returns a `matplotlib.figure.Figure` (object-oriented API, no `pyplot`),
   with a test. Pass `figures={"<key>": fig}` to `export`; reference it
   without an extension as
   `![Caption.](generated/<notebook>/figures/fig_<key>){#fig-<key>}` and cite
   it as `@fig-<key>`.
7. **To add a notebook:** copy an existing one to `notebooks/<name>.py`
   (use `[a-z][a-z0-9_]*` and avoid `provenance` and the names of
   Python's standard modules, such as `statistics`), add it
   to `[tool.doc-check] notebooks` in `pyproject.toml`, and run
   `uv run doc-compute <name>`. Table and figure names must not clash with
   other notebooks feeding the same document.
8. **Code goes in `src/my_project/`, with tests.** Notebooks call it and stay
   thin. Declare data files the results depend on with `inputs=[...]` in
   `export`. Only the full checker verifies input hashes. After a data-only
   change, run the affected notebooks explicitly or run `uv run doc-compute`.
9. **marimo rules:** each cell is a function decorated with `@app.cell`; a
   variable may be defined in only one cell; prefix cell-local names with `_`.
   Run `uv run marimo check notebooks` after editing a notebook.
10. **Citations** use keys from `document/references.bib`: `[@key]`.
11. **Cross-platform.** Use `pathlib` and the constants in `paths.py`; no
    absolute paths, no shell-only scripts.
12. **Dependencies via uv only.** `uv add` / `uv remove`; never `pip install`.
    Commit `pyproject.toml` and `uv.lock` together.
13. **Before you finish**, run, in this order, and fix anything they report:

    ```bash
    uv run ruff check
    uv run ruff format --check
    uv run marimo check notebooks
    uv run pytest
    uv run doc-compute
    uv run quarto render document
    uv run doc-check
    ```
