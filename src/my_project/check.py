"""`uv run doc-check`: check that the document and the notebooks' outputs agree.

    uv run doc-check                 # full check (errors make it exit with 1)
    uv run doc-check --allow-stale   # outdated outputs are warnings, not errors
    uv run doc-check --strict        # changed input data is an error
    uv run doc-check --pre-render    # quick freshness note; never fails

Quarto runs the --pre-render form before every render (see _quarto.yml).
"""

import argparse
import re
import sys
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

from my_project.literate import (
    file_hash,
    read_variables,
    stale_reasons,
    variables_path,
)
from my_project.settings import Settings, find_root, load_settings, notebook_name

# --- Reading documents -----------------------------------------------------

COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
FRONT_MATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
# Shortcode arguments may be quoted; {{{< ... >}}} is an escaped shortcode,
# printed as text, so it is skipped.
_ARG = r"""(?:"([^"]+)"|'([^']+)'|([^\s>"']+))"""
INCLUDE_RE = re.compile(r"(?<!\{)\{\{<\s*include\s+" + _ARG + r"\s*>\}\}(?!\})")
VAR_RE = re.compile(r"(?<!\{)\{\{<\s*var\s+" + _ARG + r"\s*>\}\}(?!\})")
# Fenced code, also indented (inside a list item).
FENCED_CODE_RE = re.compile(
    r"^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?^[ \t]*\1[ \t]*$", re.M | re.S
)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
# Pandoc citation keys: start with a letter, digit or _, may contain inner
# punctuation, never end with it. Not preceded by a word character, so e-mail
# addresses don't count, nor by a backslash (\@ is an escaped @).
CITATION_RE = re.compile(
    r"(?<![\w.@/:\\])-?@(?:\{([^}]+)\}|([A-Za-z0-9_](?:[\w:.#$%&+?<>~/-]*\w)?))"
)
# Quarto's built-in cross-reference types: figures, tables, equations,
# sections, listings, theorem-like blocks and callouts. Any other @key that
# matches a label in the same document is a custom cross-reference.
CROSSREF_PREFIXES = tuple(
    f"{kind}-"
    for kind in "fig tbl eq sec lst thm lem cor prp cnj def exm exr sol rem "
    "nte tip wrn imp cau".split()
)
ATTRIBUTE_BLOCK_RE = re.compile(r"\{([^{}\n]*)\}")
QUOTED_RE = re.compile(r""""[^"]*"|'[^']*'""")
ID_RE = re.compile(r"(?:^|\s)#([A-Za-z][\w:.-]*)")
IMAGE_RE = re.compile(r"!\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*(?:<([^>\n]+)>|([^)\s]+))")
BIB_ENTRY_RE = re.compile(r"^\s*@(\w+)\s*[{(]\s*([^,\s]+)\s*,", re.M)
MAX_INCLUDE_DEPTH = 20


@dataclass(frozen=True)
class Finding:
    level: Literal["error", "warning"]
    message: str


def strip_comments(text: str) -> str:
    return COMMENT_RE.sub("", text)


def strip_code(text: str) -> str:
    return INLINE_CODE_RE.sub("", FENCED_CODE_RE.sub("", text))


def split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """The YAML front matter as a dict, and the rest of the text."""
    match = FRONT_MATTER_RE.match(text)
    if not match:
        return {}, text
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        meta = None
    return (meta if isinstance(meta, dict) else {}), text[match.end() :]


def _argument(match: re.Match[str]) -> str:
    return next(group for group in match.groups() if group)


def find_includes(text: str) -> list[str]:
    return [_argument(m) for m in INCLUDE_RE.finditer(text)]


def expand_includes(text: str, base_dir: Path, _depth: int = 0) -> str:
    """Replace each include shortcode by the file's text, recursively.

    Paths are relative to the including file; missing files stay as they are.
    """
    if _depth >= MAX_INCLUDE_DEPTH:
        return text

    def replace(match: re.Match[str]) -> str:
        path = base_dir / _argument(match)
        if not path.is_file():
            return match.group(0)
        included = path.read_text(encoding="utf-8")
        return expand_includes(included, path.parent, _depth + 1)

    return INCLUDE_RE.sub(replace, text)


def find_var_keys(text: str) -> set[str]:
    return {_argument(m) for m in VAR_RE.finditer(text)}


def find_citation_keys(text: str) -> set[str]:
    """Citation keys (@key, [@key; @other]), without cross-references."""
    keys = set()
    for braced, plain in CITATION_RE.findall(strip_code(text)):
        key = braced or plain
        if not key.startswith(CROSSREF_PREFIXES):
            keys.add(key)
    return keys


def find_labels(text: str) -> list[str]:
    """Identifiers such as {#fig-plot} and {#tbl-summary}, repeats included.

    Only #id tokens of attribute blocks count, not a # inside a quoted value
    such as {style="color: #c0392b"}.
    """
    labels = []
    for block in ATTRIBUTE_BLOCK_RE.findall(strip_code(text)):
        labels += ID_RE.findall(QUOTED_RE.sub(" ", block))
    return labels


def find_figure_paths(text: str) -> list[str]:
    """Paths of local images, as written (often without an extension)."""
    paths = [a or b for a, b in IMAGE_RE.findall(strip_code(text))]
    return [p for p in paths if "://" not in p and not p.startswith("data:")]


def flatten_keys(variables: Mapping[str, Any], prefix: str = "") -> set[str]:
    """Dotted names of every value: {"a": {"b": "1"}} -> {"a.b"}."""
    keys = set()
    for key, value in variables.items():
        name = f"{prefix}{key}"
        if isinstance(value, Mapping):
            keys |= flatten_keys(value, f"{name}.")
        else:
            keys.add(name)
    return keys


def bibliography_keys(paths: Iterable[Path]) -> set[str]:
    keys = set()
    for path in paths:
        text = Path(path).read_text(encoding="utf-8")
        for kind, key in BIB_ENTRY_RE.findall(text):
            if kind.lower() not in {"comment", "string", "preamble"}:
                keys.add(key)
    return keys


def quarto_config(settings: Settings) -> dict[str, Any]:
    path = settings.document_dir / "_quarto.yml"
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _book_files(items: Iterable[Any]) -> list[str]:
    """Files of a book's chapter list, where parts may group chapters."""
    files = []
    for item in items:
        if isinstance(item, str):
            files.append(item)
        elif isinstance(item, Mapping):
            part = item.get("part")
            if isinstance(part, str) and part.endswith((".qmd", ".md")):
                files.append(part)
            files += _book_files(item.get("chapters", []))
    return files


def documents(settings: Settings) -> list[Path]:
    """The documents Quarto renders, in order.

    From `project.render` (or a book's chapters) in _quarto.yml; otherwise
    every .qmd file in the document folder, outside generated/ and files
    starting with _ or a dot.
    """
    doc = settings.document_dir
    try:
        config = quarto_config(settings)
    except yaml.YAMLError:
        config = {}
    project = config.get("project") or {}
    book = config.get("book") or {}
    listed = project.get("render") if isinstance(project, dict) else None
    if not listed and isinstance(book, dict):
        listed = _book_files([*book.get("chapters", []), *book.get("appendices", [])])
    if listed:
        found: list[Path] = []
        for item in listed:
            item = str(item)
            if item.startswith("!"):
                excluded = set(doc.glob(item[1:]))
                found = [p for p in found if p not in excluded]
            elif any(ch in item for ch in "*?["):
                found += sorted(p for p in doc.glob(item) if p not in found)
            elif (doc / item) not in found:
                found.append(doc / item)
        return [p for p in found if p.suffix in {".qmd", ".md"}]
    return sorted(
        p
        for p in doc.rglob("*.qmd")
        if not any(
            part.startswith(("_", ".")) or part == "generated"
            for part in p.relative_to(doc).parts
        )
    )


# --- Rules -----------------------------------------------------------------

SHORTCODE_RE = re.compile(r"\{\{<.*?>\}\}", re.S)
REFS_DIV_RE = re.compile(r"^:::+\s*\{#refs[^}]*\}.*?^:::+[ \t]*$", re.M | re.S)
IMAGE_FULL_RE = re.compile(r"!\[(?:[^\[\]]|\[[^\]]*\])*\]\([^)]*\)(?:\{[^}]*\})?")
LINK_TARGET_RE = re.compile(r"\]\([^)]*\)")
ATTRIBUTES_RE = re.compile(r"\{[^{}\n]*\}")
MATH_RE = re.compile(r"\$\$.*?\$\$|\$[^$\n]+\$", re.S)
DIV_FENCE_RE = re.compile(r"^:::.*$", re.M)
WORD_RE = re.compile(r"[^\W_]+(?:['’.,-][^\W_]+)*")


def count_words(text: str) -> int:
    """Approximate word count of the body text.

    Leaves out front matter, comments, code, shortcodes, math, citations,
    figures (with their captions), link targets and the reference list.
    """
    _, body = split_front_matter(text)
    body = strip_comments(body)
    body = FENCED_CODE_RE.sub(" ", body)
    body = REFS_DIV_RE.sub(" ", body)
    body = SHORTCODE_RE.sub(" ", body)
    body = IMAGE_FULL_RE.sub(" ", body)
    body = LINK_TARGET_RE.sub("]", body)
    body = ATTRIBUTES_RE.sub(" ", body)
    body = MATH_RE.sub(" ", body)
    body = INLINE_CODE_RE.sub(" ", body)
    body = CITATION_RE.sub(" ", body)
    body = DIV_FENCE_RE.sub(" ", body)
    return len(WORD_RE.findall(body))


def _substitute_vars(text: str, variables: Mapping[str, Any]) -> str:
    def value(match: re.Match[str]) -> str:
        node: Any = variables
        for part in _argument(match).split("."):
            if not isinstance(node, Mapping) or part not in node:
                return match.group(0)
            node = node[part]
        return str(node)

    return VAR_RE.sub(value, text)


def _bibliographies(entry: Any, base_dir: Path) -> list[Path]:
    if isinstance(entry, str):
        return [base_dir / entry]
    if isinstance(entry, list):
        return [base_dir / str(item) for item in entry]
    return []


def _rel(path: Path, settings: Settings) -> str:
    try:
        return path.relative_to(settings.root).as_posix()
    except ValueError:
        return str(path)


def _check_freshness(
    settings: Settings, variables: Mapping[str, Any], allow_stale: bool, strict: bool
) -> list[Finding]:
    findings = []
    names = {}
    for notebook in settings.notebooks:
        name = notebook_name(notebook)
        names[name] = notebook
        rel = _rel(notebook, settings)
        if not notebook.is_file():
            findings.append(Finding("error", f"{rel} is listed but does not exist."))
            continue
        reasons = stale_reasons(notebook, settings, variables)
        if reasons == ["missing"]:
            findings.append(
                Finding(
                    "error",
                    f"{rel} has no outputs yet; run: uv run doc-compute {name}",
                )
            )
        elif reasons:
            changed = ", ".join(
                {"notebook": "the notebook", "code": "the code in src/"}.get(r, r)
                for r in reasons
            )
            findings.append(
                Finding(
                    "warning" if allow_stale else "error",
                    f"outputs of {name} are outdated ({changed} changed); "
                    f"run: uv run doc-compute {name}",
                )
            )
    for group in variables:
        if group not in names:
            findings.append(
                Finding(
                    "error",
                    f"_variables.yml has a group '{group}' that no notebook in "
                    "[tool.doc-check] produces (removed or renamed?); delete "
                    f"document/_variables.yml and document/generated/{group}, "
                    "then run: uv run doc-compute",
                )
            )
    for name, group in variables.items():
        inputs = group.get("provenance", {}).get("inputs", {})
        if name not in names or not isinstance(inputs, Mapping):
            continue
        for rel, recorded in inputs.items():
            path = settings.root / rel
            if not path.is_file():
                findings.append(
                    Finding(
                        "warning",
                        f"input {rel} of {name} is missing here; cannot verify it.",
                    )
                )
            elif file_hash(path) != recorded:
                findings.append(
                    Finding(
                        "error" if strict else "warning",
                        f"input {rel} changed since {name} last ran; "
                        f"run: uv run doc-compute {name}",
                    )
                )
    return findings


def check_project(
    settings: Settings, allow_stale: bool = False, strict: bool = False
) -> list[Finding]:
    """Every problem found, errors and warnings, in a stable order."""
    findings: list[Finding] = []
    doc_dir = settings.document_dir
    try:
        variables = read_variables(variables_path(settings))
        variables_ok = True
    except ValueError:
        variables, variables_ok = {}, False
        findings.append(
            Finding(
                "error",
                "document/_variables.yml is not valid; delete it and run: "
                "uv run doc-compute",
            )
        )
    if variables_ok:
        findings += _check_freshness(settings, variables, allow_stale, strict)
    known_vars = flatten_keys(variables)
    without_outputs = {
        notebook_name(nb)
        for nb in settings.notebooks
        if notebook_name(nb) not in variables
    }

    try:
        config = quarto_config(settings)
    except yaml.YAMLError as error:
        config = {}
        findings.append(Finding("error", f"document/_quarto.yml is not valid: {error}"))
    shared_bibs = _bibliographies(config.get("bibliography"), doc_dir)

    docs = documents(settings)
    for index, path in enumerate(docs):
        rel = _rel(path, settings)
        if not path.is_file():
            findings.append(Finding("error", f"{rel} is listed but does not exist."))
            continue
        raw = strip_comments(path.read_text(encoding="utf-8"))
        text = strip_comments(expand_includes(raw, path.parent))
        meta, _ = split_front_matter(text)

        for target in find_includes(text):
            findings.append(
                Finding("error", f"{rel}: included file {target} not found.")
            )
        for figure in find_figure_paths(text):
            candidates = [figure] + [f"{figure}.{e}" for e in ("svg", "png", "pdf")]
            if not any((path.parent / c).is_file() for c in candidates):
                findings.append(Finding("error", f"{rel}: figure {figure} not found."))
        if variables_ok:
            for key in sorted(find_var_keys(text) - known_vars):
                if key.split(".")[0] in without_outputs:
                    continue  # already reported: the notebook has no outputs
                findings.append(
                    Finding(
                        "error",
                        f"{rel}: variable {key} is not in _variables.yml "
                        "(typo, or a notebook that has not exported it yet).",
                    )
                )
        bibs = shared_bibs + _bibliographies(meta.get("bibliography"), path.parent)
        for bib in bibs:
            if not bib.is_file():
                findings.append(
                    Finding("error", f"bibliography {_rel(bib, settings)} not found.")
                )
        known_refs = bibliography_keys(b for b in bibs if b.is_file())
        labels = find_labels(text)
        cited = find_citation_keys(text) - known_refs - set(labels)
        for key in sorted(cited):
            findings.append(
                Finding("error", f"{rel}: citation @{key} is not in the bibliography.")
            )
        for label in sorted({x for x in labels if labels.count(x) > 1}):
            findings.append(
                Finding("error", f"{rel}: label #{label} is defined more than once.")
            )
        if index == 0:
            findings += _check_limits(settings, raw, path, meta, labels, variables)
    return findings


def _check_limits(
    settings: Settings,
    raw: str,
    path: Path,
    meta: Mapping[str, Any],
    labels: list[str],
    variables: Mapping[str, Any],
) -> list[Finding]:
    findings = []
    rel = _rel(path, settings)
    if settings.max_words is not None:
        # Text includes count; generated tables don't.
        own = INCLUDE_RE.sub(
            lambda m: "" if _argument(m).startswith("generated/") else m.group(0), raw
        )
        text = _substitute_vars(expand_includes(own, path.parent), variables)
        words = count_words(text)
        if words > settings.max_words:
            findings.append(
                Finding(
                    "warning",
                    f"{rel}: about {words} words, over the limit of "
                    f"{settings.max_words}.",
                )
            )
    abstract = meta.get("abstract")
    if settings.max_abstract_words is not None and isinstance(abstract, str):
        words = count_words(_substitute_vars(abstract, variables))
        if words > settings.max_abstract_words:
            findings.append(
                Finding(
                    "warning",
                    f"{rel}: abstract has about {words} words, over the limit of "
                    f"{settings.max_abstract_words}.",
                )
            )
    items = {x for x in labels if x.startswith(("fig-", "tbl-"))}
    if (
        settings.max_display_items is not None
        and len(items) > settings.max_display_items
    ):
        findings.append(
            Finding(
                "warning",
                f"{rel}: {len(items)} display items (figures plus tables), over the "
                f"limit of {settings.max_display_items}.",
            )
        )
    return findings


# --- Commands --------------------------------------------------------------


def pre_render(root: Path | None = None) -> int:
    """Quarto's pre-render hook: warn about outdated outputs. Always returns 0."""
    try:
        settings = load_settings(root or find_root())
        variables = read_variables(variables_path(settings))
        outdated, missing = [], []
        for notebook in settings.notebooks:
            reasons = stale_reasons(notebook, settings, variables)
            if reasons == ["missing"]:
                missing.append(notebook_name(notebook))
            elif reasons:
                outdated.append(notebook_name(notebook))
    except Exception as error:  # never break a render
        print(f"Note: freshness check skipped ({error})")
        return 0
    parts = []
    if outdated:
        parts.append(f"outputs of {', '.join(outdated)} are older than the analysis")
    if missing:
        parts.append(f"outputs of {', '.join(missing)} are missing")
    if parts:
        print(f"Warning: {'; '.join(parts)}; run: uv run doc-compute --outdated")
    return 0


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="doc-check",
        description="Check that the document and the notebooks' outputs agree.",
    )
    parser.add_argument(
        "--allow-stale", action="store_true", help="outdated outputs are warnings"
    )
    parser.add_argument(
        "--strict", action="store_true", help="changed input data is an error"
    )
    parser.add_argument(
        "--pre-render",
        action="store_true",
        help="only warn about outdated outputs; never fail (used by Quarto)",
    )
    args = parser.parse_args(argv)
    if args.pre_render:
        return pre_render()
    try:
        settings = load_settings()
        findings = check_project(settings, args.allow_stale, args.strict)
    except (ValueError, OSError, tomllib.TOMLDecodeError) as error:
        print(f"error: {error}")
        print("doc-check: 1 error, 0 warnings")
        return 1
    for finding in findings:
        print(f"{finding.level}: {finding.message}")
    n_errors = sum(f.level == "error" for f in findings)
    n_warnings = len(findings) - n_errors
    if findings:
        print(
            f"doc-check: {_plural(n_errors, 'error')}, {_plural(n_warnings, 'warning')}"
        )
    else:
        print("doc-check: no problems found")
    return 1 if n_errors else 0


if __name__ == "__main__":
    sys.exit(main())
