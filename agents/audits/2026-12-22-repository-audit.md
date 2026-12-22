# Repository audit · litprog-template · 22 December 2026

**Verdict.** The example reproduces on Linux. Its printed temperature results agree with the input. I would address the four high-priority findings before distributing the working tree as a template. A successful build can hide incomplete committed outputs, combine results from different runs, or change table data during typesetting. The rename script can also overwrite user files.

**Scope.** I audited the working tree on `main` at `a19f738f1a414ba0cab0e5c4d4c2987ac846cc37` plus 20 modified tracked files and two untracked manifests. The SHA-256 of `git diff --binary` was `71cbd33e630b686ac6c74990c02a34144ca9d60403db108b46760d43694b248a`. Line numbers below refer to this snapshot. The manifest checks are local changes. The committed revision uses an earlier checker and passed its own strict check before and after computation.

I used separate copies for the baseline, clean rebuild, workflow comparison, template setup and fault cases. All fault cases below are reproductions on disposable copies. No original data, generated files, source, tests or workflow files were changed by the audit.

## What passed

| Check | Observed result |
|---|---|
| Linux, uv 0.13.5, Python 3.13.13, Quarto 1.11.9 | `uv sync --locked` succeeded. The original working-tree outputs passed `uv run doc-check` before recomputation. |
| Required sequence, each command under `uv run` | `ruff check`, `ruff format --check` (24 files), `marimo check notebooks`, `pytest` (182 passed), `doc-compute`, `quarto render document`, `doc-check` all exited 0 in order. |
| Independent rebuild | All 11 output files matched byte for byte, both after full computation and after starting without the YAML or generated directory and running `doc-compute --outdated`. Strict checking passed. A second incremental run selected nothing. |
| Publication | Read the two PDFs as extracted text, both Word documents as XML and both HTML documents as parsed HTML. The tables and reported results agreed across formats. Both embedded Word PNGs and both HTML SVGs matched their notebook files byte for byte. |
| Normal setup | Renaming a fresh copy to `weather-study`, locked sync, computation and strict checking all succeeded. |

I independently grouped the CSV using Python's `csv`, `datetime`, `Decimal` and `statistics.mean`. There are 270 finite measurements, exactly one per site per day, covering all 90 dates from 1 January through 31 March 2026. The overall mean is 10.372963 °C rounded to six places, printed as 10.4 °C. All three sites warmed from January to March. The highest monthly mean is March at coast.

| Site | Days | Mean °C | Range °C | Jan °C | Feb °C | Mar °C |
|---|---:|---:|---:|---:|---:|---:|
| coast | 90 | 12.6 | 5.6–20.7 | 8.6 | 13.5 | 15.9 |
| north | 90 | 7.6 | 0.3–13.6 | 3.8 | 8.5 | 10.7 |
| valley | 90 | 10.9 | 1.9–18.8 | 6.7 | 11.9 | 14.1 |

## High priority

### 1. CI can approve a checkout that fails the first document check

`.github/workflows/checks.yml:32–51`, `src/my_project/check.py:460–481`, `README.md:275–288`.

Both `document/generated/{analysis,supplementary}/hashes.json` files were untracked during this audit. In a temporary Git repository containing the working tree without those two files, the initial strict check exited 1 with two missing-manifest errors. Computation recreated them. Both workflow Git comparisons then exited 0, even with both additions visible to Git. Rendering and the final check passed. The workflow compares YAML and tables, then figure additions and deletions. It never validates the original manifests or figure contents before replacing them.

**Acceptance.** Include both manifests with the change that requires them. Run the full checker on the checkout before computing, retain the rebuild comparison, then check the rebuilt result. Confirm that omitting either manifest or substituting a different same-name figure fails before computation. Allow legitimate platform differences in regenerated figures.

### 2. A current YAML file can validate an older table or figure directory

`src/my_project/literate.py:176–199,233–283,607–625`.

The manifest records the scalar values and files. Its values digest excludes provenance. The checker compares the notebook and code against YAML independently. A partial restore or merge can therefore mix two publications whose scalar values agree.

**Reproduction.** Save the supplementary output directory. Change only the monthly `Table` call to use `decimals=2` and run `uv run doc-compute supplementary`. The notebook digest changed and the coast row became `8.59 | 13.50 | 15.86`. Restore the entire earlier directory, including its manifest, retaining the new YAML and source. The row reverted to `8.6 | 13.5 | 15.9`. Strict checking reported no problems and `doc-compute --outdated` selected nothing. CI's table comparison can catch this specific case when data are available. Its figure comparison only checks filenames.

**Acceptance.** Bind the manifest to the same publication record as the YAML, including notebook path, source, code, dependencies, inputs and run mode. Keep platform-specific figure bytes out of the portable YAML comparison. A mixed pair should fail the full check, warn before rendering and select the affected notebook for recomputation.

### 3. Table text can shift columns or disappear in all three formats

`src/my_project/literate.py:336–351,373–389`, `tests/test_writers.py:30–62`.

Add two columns to the analysis table immediately before export in a copy.

```python
_table["Status"] = ["<LOD>", r"A\|B", "A*B*C"]
_table["Extra"] = ["one", "two", "three"]
```

Run `uv run doc-compute analysis`, `uv run quarto render document` and `uv run doc-check --strict`. All succeeded. In PDF, Word and HTML, the first status was blank, the second was `A\` with `B` in Extra and `two` lost, and the third read `ABC`. The writer adds a backslash before pipes without accounting for existing backslashes. Other text is interpreted as markup. A valid generated file can therefore print different data.

**Acceptance.** Define a literal-text default for cells and headers, with explicit opt-in for markup if needed. Round-trip the fixture through Quarto and assert every rendered cell, including its neighbor, in all three formats.

### 4. Renaming can overwrite raw inputs and delete customized metadata

`scripts/rename_project.py:7–10,32–49,83–119`, `AGENTS.md` project layout.

The script recursively replaces both placeholders in matching text files. In a synthetic project, renaming to `new-study` changed a raw JSON fixture from `{"source":"my-project","name":"my_project"}` to `{"source":"new-study","name":"new_study"}`. It also removed a customized license with the same first line and a new project's citation file that mentioned the template URL in its references. The README section matcher likewise relies on opening words. The likelihood is lower when renaming immediately after copying, as instructed.

**Acceptance.** Restrict edits to intended template files. Exclude raw data, generated outputs, unrelated files and external symlink targets. Remove only verified template metadata and sections. Test customized files that retain the first line or cite the template, and compare their bytes after renaming.

## Medium priority

### 5. A valid integer variable can print as a different number

`src/my_project/literate.py:461–464,523–537`, `tests/test_writers.py:150–157`, `README.md:196–205`.

Export `9007199254740993` both as a Python integer and as its decimal string under two keys. Print them side by side using variable shortcodes. The YAML preserved the integer, but PDF, Word and HTML printed **9007199254740992** for it and **9007199254740993** for the string. Strict checking passed. The current large-integer test exercises formatting and table Markdown only.

**Acceptance.** Serialize exact integer variables as quoted decimal text or reject unsafe values with a clear instruction to use `fmt`. Check nested values and both signs around the precision boundary in rendered outputs.

### 6. Removed notebooks can still supply unchecked tables and figures

`src/my_project/check.py:484–540,688–726`, `README.md:259–261`.

Remove supplementary from the configured notebook list and move its source and the YAML aside. Leave its generated directory. Keep the table include and figure in the supplementary document while removing the supplementary variable references. Recompute. Strict checking passed, incremental computation selected nothing and Quarto rendered the old table and figure. The checker looks for extra YAML groups but never reconciles all generated directories with their owners.

**Acceptance.** Report unowned published directories and references into them, distinguishing hidden staging and backup directories. Name the obsolete path and leave deletion to the author. Keep ordinary author-supplied assets outside the generated tree valid.

### 7. A successful process and a successful publication can disagree

`src/my_project/compute.py:64–77`, `src/my_project/literate.py:211–230,607–625`, `tests/test_compute.py:37–49`.

Replacing the notebook's final `app.run()` with `pass` made `doc-compute analysis` exit 0 without publishing. The subsequent checker caught stale output. Conversely, raising an exception immediately after `app.run()` made computation exit 1, yet the newly written output passed strict checking and the incremental rerun skipped it. The existing rollback protects file replacement failures, while the subprocess can still fail after export.

**Acceptance.** Require one publication for the selected notebook and finalize it only after a successful run. Exercise no export, wrong or repeated export, failure after export and a normal repeat producing identical bytes. Preserve the previous complete publication on failure.

### 8. Some accepted project names break setup or leave a partial rename

`scripts/rename_project.py:57–97`, `src/my_project/compute.py:68–72`, `notebooks/analysis.py:11`.

A fresh rename to `analysis` and locked sync succeeded. Computation failed with `'analysis' is not a package` because the notebook shadows the renamed package. In a separate copy with a nonempty `src/weather_study/`, renaming to `weather-study` failed at the directory move after rewriting package references. Retrying with `other-study` reported success but left the configuration pointing at `weather_study`.

**Acceptance.** Preflight notebook, import and destination conflicts before writing. Leave all files unchanged on rejection or failure. Exercise the full rename, locked sync, compute and check sequence for a valid name.

### 9. An unnamed integer index can silently lose identifiers

`src/my_project/literate.py:350–357,384–386`, `tests/test_writers.py:160–166`, `README.md:209–211`.

Passing `pd.DataFrame({"mean": [1.2, 3.4]}, index=[101, 205])` to the table writer succeeded. Only the two means appeared. The guard treats every unnamed integer index as disposable row numbers, including participant IDs. The existing test intentionally permits filtered row numbers, which are indistinguishable from some meaningful identifiers.

**Acceptance.** Allow a default positional range automatically. Require an explicit reset or discard decision for ambiguous indexes. Include unnamed IDs, filtered row numbers and ordinary zero-based tables in regression tests.

### 10. References inside exported text escape the checker

`src/my_project/check.py:418–427,727–738,762–783`, `README.md:294–311`.

Export a string `See @fig-missing` and insert it with a variable shortcode. Quarto warned and printed `See ?@fig-missing` in all three formats while returning success. Strict checking also passed. The checker verifies the key and scans the original prose for references. It only substitutes variable values for word counts.

**Acceptance.** Check the expanded prose that Quarto interprets, or make exported text literal by contract. Cover missing and valid references from variables and literal text that resembles markup. Require the missing reference to fail if it remains active markup.

### 11. The example can make false claims after a data update

`src/my_project/analysis.py:30–43`, `notebooks/analysis.py:79–89`, `document/index.qmd:30–33,66–70`.

In a separate fixture under processed data, duplicate the first reading and subtract 10 °C from each March north reading. Point both notebook copies at that fixture. Recompute, render and run strict checking. The summary reported 91 days at north within 90 distinct dates. Its January and March means were 3.7 and 0.7 °C. The rendered prose still said measurements occurred once a day at each site and every site grew warmer. The supplied dataset satisfies both statements.

**Acceptance.** Test site/date uniqueness, coverage and finite temperatures before publishing the daily example. Derive the trend statement from the computed results or use neutral wording. Test a duplicate, a missing day and a cooling site.

## Presentation issues in the supplied example

### 12. The main HTML needs a network resource to typeset math · Medium

`document/_quarto.yml:30–33`, `document/index.qmd:32–37`.

The configuration describes a self-contained HTML file. The built `index.html` contains TeX in math spans and a script that dynamically loads `https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml-full.js`. I opened the local file in headless Chrome with a fresh profile, DNS resolution blocked and an unreachable proxy. After six seconds of virtual time the DOM still contained raw inline and display TeX, including the site-mean equation. No MathJax containers appeared. The figure SVG is embedded.

**Acceptance.** Use an offline-capable math representation or document the network dependency. Verify inline and display equations in a fresh browser profile with network access disabled.

### 13. Typst produces duplicate and empty bibliography headings · Low

`document/index.qmd:72–75`, `document/_quarto.yml:16–19,24–26`.

Text extracted from page 2 of the main PDF shows “References” immediately followed by “Bibliography” and the two entries. Page 2 of the supplementary PDF ends with “Bibliography” and no entries. The other two formats do not show those extra headings.

**Acceptance.** Give the main PDF a single references heading and suppress the empty supplementary bibliography. Verify both PDFs and retain the two main citations in HTML and Word.

## Follow-up order and limits

1. Check the committed files before rebuilding, then connect each output directory to its source record and owner (1, 2, 6).
2. Add rendered-value regression cases (3, 5, 9, 10) and restrict the rename script's write set before new projects depend on it (4, 8).
3. Test the publication lifecycle (7), data assumptions (11) and deliverable quality (12, 13).

This was a local Linux audit. I did not run hosted Actions, macOS, Windows, interactive editor sessions or live preview. The workflow reproduction used its actual comparison commands in a disposable Git repository. PDF and Word checks covered extracted content and embedded assets where stated, without a visual layout review in desktop Word. The documented data-only behavior of `--outdated` and warning for unavailable inputs are intentional and excluded from the findings.
