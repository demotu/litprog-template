# my-project

A template for documents built by literate programming: a journal paper, a
report, a thesis or course notes. **marimo notebooks compute every number,
table and figure and write them to files; Quarto only typesets them.** No
document runs code.

Use the same commands on macOS, Ubuntu and Windows in an editor, a terminal
or an AI assistant.

## Why computing and writing are separate

Literate programming keeps an analysis and its description together
(Knuth, 1984). This template follows the variant in which the two are separate
steps joined by files (Gentleman and Temple Lang, 2007), as in the
[ihds_balance_paper](https://github.com/BMClab/ihds_balance_paper) repository
it generalizes:

- Writing, proofreading and rendering need only Quarto and the committed
  outputs, not the data or a working analysis. Co-authors can edit the text
  without running anything.
- Every reported value comes from a notebook; the text never holds a
  hand-typed result.
- Renders are fast, and an analysis error can never break or change them.
- The outputs are committed, so `git diff` shows exactly which numbers changed.
- Freshness is checked, not assumed: the outputs record hashes of the
  notebook, code, libraries and data that produced them, and of the outputs
  themselves, so a hand-edited number is caught too.

## How it works

```text
notebooks/<name>.py (marimo), one or more
   ├── loads data (data/raw/...) and calls functions from src/my_project/
   ├── computes numbers, tables and figures
   └── last cell: one export(...) call, which writes
         document/_variables.yml             (its group of values + hashes)
         document/generated/<name>/tables/   (tbl_*.qmd)
         document/generated/<name>/figures/  (fig_*.svg, .pdf, .png)
         document/generated/<name>/hashes.json  (to detect edited outputs)
                    │
                    ▼
document/*.qmd (Quarto; never runs code)
   ├── numbers:   {{< var <name>.key >}}
   ├── tables:    {{< include generated/<name>/tables/tbl_x.qmd >}}, cited as @tbl-x
   ├── figures:   ![Caption](generated/<name>/figures/fig_x){#fig-x}, cited as @fig-x
   └── citations: [@key], from references.bib
                    │
                    ▼
document/_build/   PDF (Typst, no LaTeX needed), Word and HTML
```

The example has two notebooks: `notebooks/analysis.py` feeds the main
document (`document/index.qmd`) and `notebooks/supplementary.py` feeds
`document/supplementary.qmd`. Both expect one finite temperature per site
per calendar day across the entire date range. The example loader rejects
missing dates or sites, duplicate readings and gaps.

## One-time setup (each computer)

1. Install uv.

   macOS and Ubuntu:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Windows (PowerShell):

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

2. Install [Git](https://git-scm.com/) and an editor:
   [VS Code](https://code.visualstudio.com/) or
   [Positron](https://positron.posit.co/). The editor is optional: every step
   is a terminal command.

`uv sync` selects Python 3.13 from `.python-version` and downloads it if needed.
The Python patch version can vary. Quarto and the other packages are pinned
in `uv.lock` and installed in the project's environment.

**When to use Quarto's own installer instead.** The Quarto that uv installs
only works inside the project (through `uv run` or the editor). Install Quarto
from [quarto.org](https://quarto.org/docs/get-started/) as well if you want
the `quarto` command everywhere, for example for a standalone `.qmd` file or an
R project. Install it instead (and run `uv remove --dev quarto-cli`) if
`uv sync` cannot download Quarto on your network, or if your IT department only
allows official installers. Both can coexist, and the commands below stay the
same: `uv run quarto` falls back to the system Quarto. `_quarto.yml` requires
Quarto 1.11 or later, whichever copy you use.

## Start a new project

1. Make a copy: on GitHub, click **Use this template**. Otherwise, copy the
   folder (without `.venv` or `document/_build`) and run `git init`.
2. Give it your project's name (lowercase, hyphens allowed):

   ```bash
   uv run --no-project python scripts/rename_project.py your-project-name
   ```

   Choose a name distinct from the notebooks, Python modules and installed
   dependencies. The script updates the template sources, tests and project
   configuration. It leaves data and generated outputs alone. It removes
   unchanged copies of the template's `LICENSE`, `CITATION.cff` and their
   README sections so you can choose your own license
   ([choosealicense.com](https://choosealicense.com) helps; papers and theses
   often use one license for the code and another, such as CC BY 4.0, for the
   text).

3. Install everything, then recompute the outputs (the rename changed the code
   they record):

   ```bash
   uv sync
   ```

   ```bash
   uv run doc-compute
   ```

4. Render and check the example:

   ```bash
   uv run quarto render document
   ```

   ```bash
   uv run doc-check
   ```

   The documents are in `document/_build/`.

5. Open the folder in your editor and accept the recommended extensions.
   **Positron users:** skip Microsoft's Python extension; Positron has its own
   Python support (it treats that extension as conflicting) and already
   includes Quarto.

Then replace the example: your data in `data/raw/`, your code in
`src/your_project/`, your notebooks in `notebooks/`, your text in `document/`.

## Commands

Run from the project folder. They are the same on macOS, Ubuntu and Windows,
and they are everything you need: the editor tasks, the optional Makefile, CI
and AGENTS.md all use exactly these.

| Step | Command |
|---|---|
| Install or update everything | `uv sync` |
| Run every notebook, rewrite the outputs | `uv run doc-compute` |
| Run one notebook | `uv run doc-compute analysis` |
| Run only the notebooks whose outputs are outdated | `uv run doc-compute --outdated` |
| Render PDF, Word and HTML | `uv run quarto render document` |
| Live preview while writing | `uv run quarto preview document` |
| Check the document against the outputs | `uv run doc-check` |
| All three in order | `uv run doc-compute && uv run quarto render document && uv run doc-check` |
| Edit notebooks interactively | `uv run marimo edit notebooks` |
| Run the tests | `uv run pytest` |

The chained line works in bash, zsh and PowerShell 7. Windows PowerShell 5.1
has no `&&`: run the three commands one by one there.

A notebook is also a plain script: `uv run python notebooks/analysis.py` runs
it and writes its outputs. Only `uv run doc-compute` marks outputs as up to
date, though: `doc-check` reports those of any other run as interactive.

## Writing day to day

- **In VS Code or Positron:** open a `.qmd` file and run **Quarto: Preview**
  (`Ctrl+Shift+K`, `⌘⇧K` on Mac). The rendered document appears beside the
  source and refreshes on save. **Terminal → Run Task** lists the commands
  above; **Run Build Task** (`Ctrl+Shift+B`, `⌘⇧B`) computes, renders and
  checks.
- **In a terminal:** `uv run quarto preview document` opens a live preview in
  the browser.
- **Notebooks:** `uv run marimo edit notebooks` opens marimo's notebook list in
  the browser. marimo reruns dependent cells as you edit, so the export cell
  rewrites the outputs whenever its inputs change. The editor may still hold
  old code or data in memory, so these outputs are marked interactive: run
  `uv run doc-compute --outdated` when you finish editing.

Before rendering, Quarto runs `document/_freshness.ts`. The hook calls
`uv run --no-sync --quiet doc-check --pre-render` in the existing environment.
If uv or the environment is unavailable, it prints a note and skips the check.
Rendering continues. A notebook edit produces a warning like this one.

```text
Warning: outputs of analysis are older than the analysis; run: uv run doc-compute --outdated
```

The render still goes ahead; run the suggested command when you are ready.

## Recipes

### Add a number

1. In the notebook, add a key to the `variables` dict that the last cell
   exports. The value is the text to print, formatted in Python:
   `"n_outliers": fmt(n_outliers)` or `"mean_age": fmt(age.mean(), 1)`.
2. Run the notebook: `uv run doc-compute analysis` (or run the cell in marimo).
3. In the document, write `{{< var analysis.n_outliers >}}`. Values work in the
   body, in captions and in the YAML `abstract`.

Values must be text or whole numbers: `fmt(x, decimals)` is the one place where
numbers are formatted (`fmt(8504)` gives `8,504`). Groups nest:
`{"stats": {"mean": "9.6"}}` becomes `{{< var analysis.stats.mean >}}`.
The exporter quotes integers of magnitude 2⁵³ or greater to preserve every
digit. Variable text can contain Markdown. The checker follows citations and
cross-references in the values used in the document.

### Add a table

1. Build a pandas DataFrame in the notebook, with the column names you want
   printed. Only unnamed consecutive row numbers starting at zero can be
   omitted automatically. Call `reset_index()` to print labels or
   `reset_index(drop=True)` to discard them explicitly after filtering.
   Column names and cells are literal text. Captions can use Markdown.
2. Add it to the export call:
   `tables={"summary": Table(df, "Caption.", decimals=1)}`. `decimals` and
   `thousands` can also be dicts per column (e.g. `thousands={"Year": False}`).
3. Run the notebook, then put the table in the document and cite it:

   ```markdown
   @tbl-summary gives ...

   {{< include generated/analysis/tables/tbl_summary.qmd >}}
   ```

### Add a figure

1. Write a function in `src/my_project/plots.py` that returns a matplotlib
   `Figure` (use `Figure(layout="constrained")`, not `pyplot`), and test it.
2. Add it to the export call: `figures={"timeseries": fig}`. The figure is
   saved as SVG, PDF and PNG.
3. Run the notebook, then reference it without an extension:

   ```markdown
   ![Caption.](generated/analysis/figures/fig_timeseries){#fig-timeseries}
   ```

   Quarto uses the SVG for PDF and HTML and the PNG for Word. The PDF copy is
   there for journal submissions.

### Add a notebook

1. Copy `notebooks/supplementary.py` to a file such as `notebooks/chapter_2.py`.
   Start with a lowercase letter and use only lowercase letters, digits and
   underscores (`[a-z][a-z0-9_]*`). The name `provenance` is reserved, and so
   are the names of Python's own modules, such as `statistics` or `signal`.
   The name becomes
   the group in `_variables.yml` and the folder under `document/generated/`.
2. Add it to the list in `pyproject.toml`:

   ```toml
   [tool.doc-check]
   notebooks = ["notebooks/analysis.py", "notebooks/supplementary.py", "notebooks/chapter_2.py"]
   ```

3. Run `uv run doc-compute chapter_2`, then use `{{< var chapter_2.... >}}` in
   any document.

Labels must be unique within a document: if two notebooks feed the same
document, give their tables and figures different names.

To **remove or rename** a notebook, update the list, delete
`document/_variables.yml` and the notebook's folder in `document/generated/`,
and run `uv run doc-compute`.

### Use data that changes

Pass the data files to the export call (`inputs=[DATA_RAW / "file.csv"]`). Their
hashes are recorded, and `doc-check` warns when a file changed after the
notebook last ran (an error with `uv run doc-check --strict`). Don't change
data files while `doc-compute` is running: they are hashed at the end of the run.

Pre-render and `doc-compute --outdated` check notebook source, package code,
runtime dependency versions and the outputs themselves. They skip input files
so previews stay fast.
After changing only data, run `uv run doc-compute` or name the affected notebook.

## Edited by hand, or generated

| Path | Who writes it | Committed |
|---|---|---|
| `document/*.qmd`, `references.bib`, `_quarto.yml`, `reference.docx` | you | yes |
| `notebooks/*.py`, `src/`, `tests/` | you | yes |
| `data/raw/` | you (inputs; treat as read-only) | yes, if allowed |
| `document/_variables.yml`, `document/generated/` | the notebooks | yes, never edit |
| `document/_build/` | Quarto | no |
| `.venv/` | uv | no |

The first line of the variables file and each table identifies its source.
Figures carry the same information in their metadata. The editor settings
mark generated files read-only.

Each notebook run stages its files separately. `doc-compute` publishes them
only after exactly one export from the selected notebook and a successful
exit. It locks the shared variables file during publication and restores
the previous files if replacing the YAML fails. Commit each notebook's
`hashes.json` with its outputs. It ties the files to the values and provenance
in the YAML. Wait for computation to finish before rendering.

## What `doc-check` verifies

`uv run doc-check` reads the documents Quarto renders (includes expanded,
front matter included) and the notebooks' outputs. Resolve nested includes
relative to the main document, or start a path with `/` for the Quarto project
root. The checker recognizes inline and reference-style Markdown images,
bibliography files and inline YAML `references`.

| Rule | Level |
|---|---|
| A `{{< var >}}` key that is not in `_variables.yml` | error |
| A citation key that is not in the bibliography, or a broken `@fig-` / `@tbl-` / `@eq-` / `@sec-` cross-reference | error |
| An included file (or circular include) or a figure (including required output formats) that does not exist | error |
| A notebook whose outputs are outdated (notebook, code in `src/` or library versions changed) | error (warning with `--allow-stale`) |
| Outputs exported outside `doc-compute` (from the marimo editor, for example) | error (warning with `--allow-stale`) |
| Values, tables or figures edited, added or deleted by hand | error |
| An unowned group in `_variables.yml` or directory in `generated/`, or a listed notebook with no outputs | error |
| A label (`#fig-...`, `#tbl-...`) defined twice in one document | error |
| A declared input file that changed (error with `--strict`) or is missing | warning |
| Optional limits on words, abstract words and figures plus tables | warning |

Turn the limits on in `pyproject.toml`, under `[tool.doc-check]`:
`max-words`, `max-abstract-words` and `max-display-items`. Word counts are
approximate: body text after values are filled in, without front matter,
comments, figure captions, tables or the reference list.

## The tools

### uv: Python, libraries and tools

[uv](https://docs.astral.sh/uv/) installs Python itself, creates the project's
environment (`.venv`) and installs the libraries and tools listed in
`pyproject.toml`, at the exact versions recorded in `uv.lock`. One fast tool
replaces pyenv, venv, pip and pip-tools, and works the same on every system.

| Task | Command |
|---|---|
| Install or update the environment | `uv sync` |
| Add a library | `uv add polars` |
| Add a tool used only for development | `uv add --dev <name>` |
| Remove a library | `uv remove <name>` |
| Run a command in the environment | `uv run <command>` |
| Upgrade all versions in `uv.lock` | `uv lock --upgrade`, then `uv sync` |

Commit `pyproject.toml` and `uv.lock` together. Never `pip install`.

### marimo: notebooks

[marimo](https://marimo.io/) is a Python notebook saved as a plain `.py` file.
It is reactive: change a cell and the cells that depend on it rerun, so what
you see always matches the code, with no hidden state. Notebooks diff cleanly
in git and run as scripts, which is how `doc-compute` runs them.

| Task | Command |
|---|---|
| Open the notebooks in the browser | `uv run marimo edit notebooks` |
| Check them for mistakes | `uv run marimo check notebooks` |
| Run one as a script | `uv run python notebooks/analysis.py` |

Two rules: a variable may be defined in only one cell, and names starting with
`_` stay local to their cell. Keep reusable code in `src/my_project/`, with
tests; notebooks call it.

### Quarto: documents

[Quarto](https://quarto.org/) turns Markdown into PDF, Word and HTML, with
citations, cross-references (`@fig-x`, `@tbl-x`, `@eq-x`) and equations. PDF
output uses Typst, which Quarto includes, so no LaTeX installation is needed.
HTML uses native MathML for offline equations. All three formats use
the same citation processor. Shared settings are in `document/_quarto.yml`.

| Task | Command |
|---|---|
| Render every document in every format | `uv run quarto render document` |
| Render one document | `uv run quarto render document/index.qmd` |
| Live preview | `uv run quarto preview document` |

### VS Code or Positron: the editor

Both editors read the project's `.vscode/` folder: recommended extensions,
settings (Ruff formatting on save, wrapped prose, Quarto from `.venv`) and
tasks. [Positron](https://positron.posit.co/) is a data-science editor built on
the same core as VS Code; it includes Python and Quarto support. Neither is
required.

## Other document types

- **Thesis or course notes:** make `document/` a
  [Quarto book](https://quarto.org/docs/books/): set `type: book` in
  `_quarto.yml` and list the chapters under `book: chapters:` (instead of
  `project: render:`). Use one notebook per chapter or lecture, each with its
  own group of values. `doc-check` reads the chapter list.
- **Journal style:** download the journal's `.csl` file from the
  [Zotero style repository](https://www.zotero.org/styles), save it in
  `document/csl/` and uncomment the `csl:` line in `_quarto.yml`.
- **Word styles:** edit the styles (not the text) in `document/reference.docx`;
  Word output copies its fonts, headings and margins.
- **LaTeX PDF:** if a journal requires LaTeX, run `uv run quarto install tinytex`
  once and add a `pdf` format to `_quarto.yml`.

## References with Zotero (optional)

With the [Better BibTeX](https://retorque.re/zotero-better-bibtex/) plugin,
right-click a Zotero collection, choose **Export Collection**, pick **Better
BibTeX**, tick **Keep updated** and save it as `document/references.bib`.
Zotero then rewrites the file whenever the collection changes, and its citation
keys are the ones you write as `[@key]`.

## Optional Makefile

If you have `make` (macOS and Ubuntu usually do), `make` computes, renders and
checks, and `make compute`, `make render`, `make preview`, `make check`,
`make edit` and `make test` run single steps. Each target runs one command from
the table above; nothing depends on make.

## Automatic checks (CI)

On GitHub, every push and pull request runs, on macOS, Ubuntu and Windows: lint,
formatting, tests, the marimo check, `doc-check --strict` on the committed
outputs before recomputing, every notebook, a comparison of the
recomputed values and tables with the committed ones, the render and
`doc-check` (see the **Actions** tab and `.github/workflows/checks.yml`).

If your data cannot be in the repository (private or too large), delete the
**Compute** and **Outputs match the committed ones** steps from the workflow;
the rest still runs on the committed outputs.

## Working with AI assistants

[`AGENTS.md`](AGENTS.md) explains how the project works and which commands
to run. AI assistants can use the entire workflow from a terminal.

## Troubleshooting

- **`uv sync` fails while installing `quarto-cli`.** This package downloads
  Quarto from GitHub during installation, which some networks block. Install
  Quarto from [quarto.org](https://quarto.org/docs/get-started/) instead, then
  run `uv remove --dev quarto-cli`.
- **`doc-check` reports an unknown variable.** Check the spelling, then run the
  notebook that should export it (`uv run doc-compute <name>`).
- **The render shows `?var:...`** in place of a number: same cause; Quarto
  prints this for a missing value.
- **The render prints `Note: freshness check skipped`.** uv is not
  installed (or not on the editor's `PATH`), or `pyproject.toml` has an error.
  The render still works; run `uv run doc-check` in a terminal to see what is
  wrong.
- **The editor doesn't pick up the environment.** Run **Python: Select
  Interpreter** and choose `.venv`.
- **Figures changed although the analysis did not.** Library upgrades can
  change figure files slightly. CI compares values and tables exactly. For
  figures it verifies the committed bytes against their manifests, then checks
  filenames across platforms because regenerated figure bytes can differ.

## Credits

The workflow generalizes
[BMClab/ihds_balance_paper](https://github.com/BMClab/ihds_balance_paper).

- Knuth, D. E. (1984). Literate programming. *The Computer Journal*, 27(2),
  97–111. <https://doi.org/10.1093/comjnl/27.2.97>
- Gentleman, R., and Temple Lang, D. (2007). Statistical analyses and
  reproducible research. *Journal of Computational and Graphical Statistics*,
  16(1), 1–23. <https://doi.org/10.1198/106186007X178663>

## License

The template itself is under [MIT No Attribution](LICENSE): copy, change and
relicense it freely, with no notice to keep. Projects made from it start
without a license (see [Start a new project](#start-a-new-project)).

## Citation

To cite the template across all versions, use the Zenodo DOI
[10.5281/zenodo.25134840](https://doi.org/10.5281/zenodo.25134840).
GitHub's **Cite this repository** button uses [CITATION.cff](CITATION.cff).
To cite a specific release, use its own DOI on Zenodo.
