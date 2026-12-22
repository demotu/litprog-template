"""`uv run doc-check`: check that the document and the notebooks' outputs agree.

    uv run doc-check                 # full check (errors make it exit with 1)
    uv run doc-check --allow-stale   # outdated outputs are warnings, not errors
    uv run doc-check --strict        # changed input data is an error
    uv run doc-check --pre-render    # quick freshness note; never fails

Quarto runs the --pre-render form before every render (see _quarto.yml).
"""

import argparse
import json
import re
import sys
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote

import yaml
from markdown_it import MarkdownIt

from my_project.literate import (
    INTERACTIVE,
    MANIFEST_NAME,
    altered_outputs,
    file_hash,
    read_variables,
    stale_reasons,
    variables_path,
)
from my_project.settings import (
    Settings,
    find_root,
    load_settings,
    notebook_name,
)

# --- Reading documents -----------------------------------------------------

COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
FRONT_MATTER_RE = re.compile(
    r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.S
)
# Shortcode arguments may be quoted; {{{< ... >}}} is an escaped shortcode,
# printed as text, so it is skipped.
_ARG = r"""(?:"([^"]+)"|'([^']+)'|([^\s>"']+))"""
INCLUDE_RE = re.compile(r"(?<!\{)\{\{<\s*include\s+" + _ARG + r"\s*>\}\}(?!\})")
VAR_RE = re.compile(r"(?<!\{)\{\{<\s*var\s+" + _ARG + r"\s*>\}\}(?!\})")
# Fenced code, also indented (inside a list item).
FENCED_CODE_RE = re.compile(
    r"^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?^[ \t]*\1[ \t]*\r?$", re.M | re.S
)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
MATH_RE = re.compile(
    r"(?<!\\)\$\$.*?\$\$|(?<!\\)\$(?!\s)(?:\\\$|[^$\n])+(?<!\s)\$(?!\d)", re.S
)
STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>.*?</style>", re.I | re.S)
EXAMPLE_LABEL_RE = re.compile(r"^[ \t]*\(@([A-Za-z0-9_-]+)\)", re.M)
# Pandoc citation keys: start with a letter, digit or _, may contain inner
# punctuation, never end with it. Not preceded by a word character, so e-mail
# addresses don't count, nor by a backslash (\@ is an escaped @).
CITATION_RE = re.compile(
    r"(?<![\w.@/:\\])-?@(?:\{([^}]+)\}|(\w(?:[\w:.#$%&+?<>~/-]*\w)?))"
)
# Quarto's built-in cross-reference types: figures, tables, equations,
# sections, listings, theorem-like blocks and callouts. See also crossref.custom.
CROSSREF_PREFIXES = tuple(
    f"{kind}-"
    for kind in "fig tbl eq sec lst thm lem cor prp cnj def exm exr sol rem "
    "nte tip wrn imp cau".split()
)
CHECKED_CROSSREF_PREFIXES = ("fig-", "tbl-", "eq-", "sec-")
# {#id .class key="value"}: may wrap over lines (but not across a blank line),
# and quoted values may contain braces.
ATTRIBUTE_BLOCK_RE = re.compile(
    r"""\{((?:"[^"]*"|'[^']*'|[^{}"'\n]|\n(?![ \t]*\n))*)\}"""
)
QUOTED_RE = re.compile(r""""[^"]*"|'[^']*'""")
ID_RE = re.compile(r"(?:^|\s)#([A-Za-z][\w:.-]*)")
MARKDOWN = MarkdownIt()
BIB_ENTRY_RE = re.compile(r"^\s*@(\w+)\s*[{(]\s*([^,\s]+)\s*,", re.M)
MAX_INCLUDE_DEPTH = 20


@dataclass(frozen=True)
class Finding:
    level: Literal["error", "warning"]
    message: str


def _read_text(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8-sig").replace("\r\n", "\n")


def strip_comments(text: str) -> str:
    return COMMENT_RE.sub("", text)


def strip_code(text: str) -> str:
    return INLINE_CODE_RE.sub("", FENCED_CODE_RE.sub("", text))


def _strip_non_prose(text: str) -> str:
    return STYLE_BLOCK_RE.sub(" ", MATH_RE.sub(" ", strip_code(text)))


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


def _front_matter_error(text: str) -> str | None:
    match = FRONT_MATTER_RE.match(text)
    if not match:
        return None
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as error:
        return str(error)
    if meta is not None and not isinstance(meta, dict):
        return "front matter must be a YAML mapping"
    return None


def _argument(match: re.Match[str]) -> str:
    return next(group for group in match.groups() if group)


def _resolve_doc_path(target: str, base_dir: Path, doc_dir: Path | None = None) -> Path:
    if target.startswith("/") and doc_dir is not None:
        return doc_dir / target.lstrip("/")
    return base_dir / target


def find_includes(text: str) -> list[str]:
    return [_argument(m) for m in INCLUDE_RE.finditer(text)]


def expand_includes(
    text: str,
    base_dir: Path,
    _depth: int = 0,
    *,
    doc_dir: Path | None = None,
    _stack: frozenset[Path] = frozenset(),
    cycles: list[str] | None = None,
    strip_html_comments: bool = False,
    exclude_dir: Path | None = None,
) -> str:
    """Replace each include shortcode by the file's text, recursively.

    Paths stay relative to the main document (or `doc_dir` when starting
    with `/`); missing files stay as they are.
    """
    if _depth >= MAX_INCLUDE_DEPTH:
        return text

    def replace(match: re.Match[str]) -> str:
        target = _argument(match)
        path = _resolve_doc_path(target, base_dir, doc_dir)
        resolved = path.resolve()
        if exclude_dir is not None and resolved.is_relative_to(exclude_dir):
            return ""
        if resolved in _stack:
            if cycles is not None:
                cycles.append(target)
            return ""
        if not path.is_file():
            return match.group(0)
        included = _read_text(path)
        if strip_html_comments:
            included = strip_comments(included)
        return expand_includes(
            included,
            base_dir,
            _depth + 1,
            doc_dir=doc_dir,
            _stack=_stack | {resolved},
            cycles=cycles,
            strip_html_comments=strip_html_comments,
            exclude_dir=exclude_dir,
        )

    return INCLUDE_RE.sub(replace, text)


def find_var_keys(text: str) -> set[str]:
    return {_argument(m) for m in VAR_RE.finditer(text)}


def _all_at_keys(text: str) -> set[str]:
    stripped = _strip_non_prose(text)
    examples = set(EXAMPLE_LABEL_RE.findall(stripped))
    keys = set()
    for braced, plain in CITATION_RE.findall(stripped):
        key = braced or plain
        if key not in examples:
            # Quarto capitalizes the reference type at the start of a sentence.
            lower = key[:1].lower() + key[1:]
            keys.add(lower if lower.startswith(CROSSREF_PREFIXES) else key)
    return keys


def find_citation_keys(text: str) -> set[str]:
    """Citation keys (@key, [@key; @other]), without cross-references."""
    return {k for k in _all_at_keys(text) if not k.startswith(CROSSREF_PREFIXES)}


def find_crossref_keys(text: str) -> set[str]:
    """Figure, table, equation and section cross-references (@fig-*, @sec-*...)."""
    return {k for k in _all_at_keys(text) if k.startswith(CHECKED_CROSSREF_PREFIXES)}


def find_labels(text: str) -> list[str]:
    """Identifiers such as {#fig-plot} and {#tbl-summary}, repeats included.

    Only #id tokens of attribute blocks count, not a # inside a quoted value
    such as {style="color: #c0392b"}.
    """
    labels = []
    # Shortcodes have braces and quotes of their own, e.g. in fig-alt="...".
    prose = SHORTCODE_RE.sub(" ", _strip_non_prose(text))
    for block in ATTRIBUTE_BLOCK_RE.findall(prose):
        labels += ID_RE.findall(QUOTED_RE.sub(" ", block))
    return labels


def find_figure_paths(text: str) -> list[str]:
    """Paths of local images, as written (often without an extension)."""
    paths = []
    for token in MARKDOWN.parse(text):
        for child in token.children or ():
            if child.type != "image":
                continue
            src = child.attrGet("src")
            if (
                isinstance(src, str)
                and not src.startswith(("//", "data:"))
                and "://" not in src
            ):
                paths.append(unquote(src))
    return paths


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


def _csl_ids(data: Any) -> set[str]:
    items = data.get("references", []) if isinstance(data, Mapping) else data
    if not isinstance(items, list):
        return set()
    return {
        str(entry["id"])
        for entry in items
        if isinstance(entry, Mapping) and "id" in entry
    }


def bibliography_keys(paths: Iterable[Path]) -> set[str]:
    keys = set()
    for path in paths:
        path = Path(path)
        text = _read_text(path)
        suffix = path.suffix.lower()
        if suffix == ".json":
            keys |= _csl_ids(json.loads(text))
        elif suffix in {".yml", ".yaml"}:
            keys |= _csl_ids(yaml.safe_load(text))
        else:
            for kind, key in BIB_ENTRY_RE.findall(text):
                if kind.lower() not in {"comment", "string", "preamble"}:
                    keys.add(key)
    return keys


def quarto_config(settings: Settings) -> dict[str, Any]:
    path = settings.document_dir / "_quarto.yml"
    if not path.is_file():
        return {}
    data = yaml.safe_load(_read_text(path))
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
            files += _book_files(item.get("chapters") or [])
    return files


def _default_documents(doc: Path) -> list[Path]:
    return sorted(
        p
        for p in doc.rglob("*.qmd")
        if not any(
            part.startswith(("_", ".")) or part == "generated"
            for part in p.relative_to(doc).parts
        )
    )


def _listed_documents(config: Mapping[str, Any]) -> list[Any] | None:
    project = config.get("project") or {}
    book = config.get("book") or {}
    listed = project.get("render") if isinstance(project, dict) else None
    if not listed and isinstance(book, dict):
        listed = _book_files(
            [*(book.get("chapters") or []), *(book.get("appendices") or [])]
        )
    return listed if listed else None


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
    listed = _listed_documents(config)
    if listed:
        items = [str(item) for item in listed]
        found: list[Path] = (
            _default_documents(doc)
            if all(item.startswith("!") for item in items)
            else []
        )
        for item in items:
            if item.startswith("!"):
                pattern = item[1:]
                matches = set(doc.glob(pattern))
                excluded_dirs = {p for p in matches if p.is_dir()}
                if pattern.endswith("/") and (doc / pattern).is_dir():
                    excluded_dirs.add(doc / pattern)
                found = [
                    p
                    for p in found
                    if p not in matches
                    and not any(p.is_relative_to(d) for d in excluded_dirs)
                ]
            elif (doc / item).is_dir():
                found += [
                    p
                    for p in _default_documents(doc)
                    if p.is_relative_to(doc / item) and p not in found
                ]
            elif any(ch in item for ch in "*?["):
                found += sorted(p for p in doc.glob(item) if p not in found)
            elif (doc / item) not in found:
                found.append(doc / item)
        return [p for p in found if p.suffix in {".qmd", ".md"}]
    return _default_documents(doc)


# --- Rules -----------------------------------------------------------------

SHORTCODE_RE = re.compile(r"\{\{<.*?>\}\}", re.S)
REFS_DIV_RE = re.compile(r"^:::+\s*\{#refs[^}]*\}.*?^:::+[ \t]*\r?$", re.M | re.S)
IMAGE_FULL_RE = re.compile(r"!\[(?:[^\[\]]|\[[^\]]*\])*\]\([^)]*\)(?:\{[^}]*\})?")
LINK_TARGET_RE = re.compile(r"\]\([^)]*\)")
ATTRIBUTES_RE = re.compile(r"\{[^{}\n]*\}")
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
        return match.group(0) if isinstance(node, Mapping) else str(node)

    return VAR_RE.sub(value, text)


def _bibliographies(entry: Any, base_dir: Path) -> list[Path]:
    if isinstance(entry, str):
        return [base_dir / entry]
    if isinstance(entry, list):
        return [base_dir / str(item) for item in entry]
    return []


def _required_image_extensions(config: Mapping[str, Any]) -> tuple[str, ...]:
    formats = config.get("format")
    if not isinstance(formats, Mapping):
        return ()
    exts: list[str] = []
    for fmt_cfg in formats.values():
        if isinstance(fmt_cfg, Mapping):
            ext = fmt_cfg.get("default-image-extension")
            if isinstance(ext, str):
                clean = ext.lstrip(".")
                if clean and clean not in exts:
                    exts.append(clean)
    return tuple(exts)


def _rel(path: Path, settings: Settings) -> str:
    try:
        return path.relative_to(settings.root).as_posix()
    except ValueError:
        return str(path)


def _check_outputs(
    name: str, settings: Settings, variables: Mapping[str, Any]
) -> list[Finding]:
    """Errors for outputs that differ from what the notebook published."""
    altered = altered_outputs(name, settings, variables)
    if not altered:
        return []
    folder = _rel(settings.document_dir / "generated" / name, settings)
    if altered == [MANIFEST_NAME]:
        problem = f"{folder}/{MANIFEST_NAME} is missing or not valid"
    else:
        what = [
            f"{name} values or provenance in {_rel(variables_path(settings), settings)}"
            if item == "group"
            else f"{folder}/{item}"
            for item in altered
        ]
        problem = (
            f"outputs of {name} are not what the notebook published "
            f"(edited, added or deleted: {', '.join(what)})"
        )
    return [Finding("error", f"{problem}; run: uv run doc-compute {name}")]


def _unowned_outputs(settings: Settings) -> list[str]:
    generated = settings.document_dir / "generated"
    if not generated.is_dir():
        return []
    owners = {notebook_name(nb) for nb in settings.notebooks}
    return sorted(
        _rel(path, settings)
        for path in generated.iterdir()
        if path.is_dir() and not path.name.startswith(".") and path.name not in owners
    )


def _check_freshness(
    settings: Settings, variables: Mapping[str, Any], allow_stale: bool, strict: bool
) -> list[Finding]:
    findings = []
    names = {}
    pkg_rel = _rel(settings.package_dir, settings)
    vars_rel = _rel(variables_path(settings), settings)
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
        elif reasons == [INTERACTIVE]:
            findings.append(
                Finding(
                    "warning" if allow_stale else "error",
                    f"outputs of {name} come from an interactive run, so they "
                    f"cannot be verified; run: uv run doc-compute {name}",
                )
            )
        elif reasons:
            changed = ", ".join(
                {"notebook": "the notebook", "code": f"the code in {pkg_rel}/"}.get(
                    r, r
                )
                for r in reasons
            )
            findings.append(
                Finding(
                    "warning" if allow_stale else "error",
                    f"outputs of {name} are outdated ({changed} changed); "
                    f"run: uv run doc-compute {name}",
                )
            )
        if reasons != ["missing"]:
            findings += _check_outputs(name, settings, variables)
    for group in variables:
        if group not in names:
            gen_rel = _rel(settings.document_dir / "generated" / group, settings)
            findings.append(
                Finding(
                    "error",
                    f"{vars_rel} has a group '{group}' that no notebook in "
                    "[tool.doc-check] produces (removed or renamed?); delete "
                    f"{vars_rel} and {gen_rel}, then run: uv run doc-compute",
                )
            )
    for orphan in _unowned_outputs(settings):
        findings.append(
            Finding(
                "error",
                f"{orphan} has no listed notebook. Restore its notebook or remove "
                "obsolete references and outputs.",
            )
        )
    input_hashes: dict[Path, str] = {}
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
                continue
            if path not in input_hashes:
                input_hashes[path] = file_hash(path)
            if input_hashes[path] != recorded:
                findings.append(
                    Finding(
                        "error" if strict else "warning",
                        f"input {rel} changed since {name} last ran; "
                        f"run: uv run doc-compute {name}",
                    )
                )
    return findings


@dataclass(frozen=True)
class _ParsedDoc:
    path: Path
    rel: str
    raw: str
    text: str
    meta: dict[str, Any]
    body: str
    labels: list[str]
    cycles: list[str]


def _prose_for_citations(meta: Mapping[str, Any], body: str) -> str:
    extra = [
        meta[key]
        for key in ("title", "subtitle", "abstract")
        if isinstance(meta.get(key), str)
    ]
    return "\n\n".join([*extra, body])


def _main_doc_index(docs: list[_ParsedDoc], explicit_order: bool) -> int:
    if not explicit_order:
        for idx, parsed in enumerate(docs):
            if parsed.path.name == "index.qmd":
                return idx
    return 0


def check_project(
    settings: Settings, allow_stale: bool = False, strict: bool = False
) -> list[Finding]:
    """Every problem found, errors and warnings, in a stable order."""
    findings: list[Finding] = []
    doc_dir = settings.document_dir
    vars_rel = _rel(variables_path(settings), settings)
    try:
        variables = read_variables(variables_path(settings))
        variables_ok = True
    except ValueError:
        variables, variables_ok = {}, False
        findings.append(
            Finding(
                "error",
                f"{vars_rel} is not valid; delete it and run: uv run doc-compute",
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

    quarto_rel = _rel(doc_dir / "_quarto.yml", settings)
    try:
        config = quarto_config(settings)
    except yaml.YAMLError as error:
        config = {}
        findings.append(Finding("error", f"{quarto_rel} is not valid: {error}"))
    shared_bibs = _bibliographies(config.get("bibliography"), doc_dir)
    required_exts = _required_image_extensions(config)
    project_cfg = config.get("project")
    is_book = isinstance(project_cfg, Mapping) and project_cfg.get("type") == "book"
    explicit_order = _listed_documents(config) is not None

    docs = documents(settings)
    if not docs:
        findings.append(
            Finding("warning", f"no documents found in {_rel(doc_dir, settings)}.")
        )
        return findings

    parsed_docs: list[_ParsedDoc] = []
    for path in docs:
        rel = _rel(path, settings)
        if not path.is_file():
            findings.append(Finding("error", f"{rel} is listed but does not exist."))
            continue
        source = _read_text(path)
        fm_error = _front_matter_error(source)
        if fm_error is not None:
            findings.append(
                Finding("error", f"{rel}: YAML front matter is not valid: {fm_error}")
            )
        raw = strip_comments(source)
        cycles: list[str] = []
        text = strip_comments(
            expand_includes(
                raw,
                path.parent,
                doc_dir=doc_dir,
                _stack=frozenset({path.resolve()}),
                cycles=cycles,
                strip_html_comments=True,
            )
        )
        meta, body = split_front_matter(text)
        labels = find_labels(body)
        parsed_docs.append(_ParsedDoc(path, rel, raw, text, meta, body, labels, cycles))

    book_labels = [label for d in parsed_docs for label in d.labels] if is_book else []
    book_label_set = set(book_labels)

    for parsed in parsed_docs:
        path, rel, text, meta, body, labels = (
            parsed.path,
            parsed.rel,
            parsed.text,
            parsed.meta,
            parsed.body,
            parsed.labels,
        )
        for cycle in parsed.cycles:
            findings.append(
                Finding("error", f"{rel}: circular include involving {cycle}.")
            )
        for target in find_includes(text):
            findings.append(
                Finding("error", f"{rel}: included file {target} not found.")
            )
        for figure in find_figure_paths(text):
            resolved = _resolve_doc_path(figure, path.parent, doc_dir)
            if resolved.is_file():
                continue
            if Path(figure).suffix:
                findings.append(Finding("error", f"{rel}: figure {figure} not found."))
                continue
            if required_exts:
                missing_exts = [
                    ext
                    for ext in required_exts
                    if not (resolved.parent / f"{resolved.name}.{ext}").is_file()
                ]
                if len(missing_exts) == len(required_exts):
                    findings.append(
                        Finding("error", f"{rel}: figure {figure} not found.")
                    )
                elif missing_exts:
                    missing_str = ", ".join(f".{ext}" for ext in missing_exts)
                    findings.append(
                        Finding(
                            "error",
                            f"{rel}: figure {figure} is missing format(s) "
                            f"{missing_str}.",
                        )
                    )
            else:
                candidates = [
                    resolved.parent / f"{resolved.name}.{ext}"
                    for ext in ("svg", "png", "pdf")
                ]
                if not any(c.is_file() for c in candidates):
                    findings.append(
                        Finding("error", f"{rel}: figure {figure} not found.")
                    )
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
        bibs = list(
            dict.fromkeys(
                shared_bibs + _bibliographies(meta.get("bibliography"), path.parent)
            )
        )
        valid_bibs: list[Path] = []
        for bib in bibs:
            if not bib.is_file():
                findings.append(
                    Finding("error", f"bibliography {_rel(bib, settings)} not found.")
                )
            else:
                valid_bibs.append(bib)
        known_refs = _csl_ids(config) | _csl_ids(meta)
        for bib in valid_bibs:
            try:
                known_refs |= bibliography_keys([bib])
            except (json.JSONDecodeError, yaml.YAMLError) as error:
                findings.append(
                    Finding(
                        "error",
                        f"bibliography {_rel(bib, settings)} is not valid: {error}",
                    )
                )
        prose = _substitute_vars(_prose_for_citations(meta, body), variables)
        label_scope = book_label_set if is_book else set(labels)
        custom = set()
        for source in (config, meta):
            crossref = source.get("crossref")
            if isinstance(crossref, dict):
                for item in crossref.get("custom") or []:
                    if isinstance(item, dict) and isinstance(item.get("key"), str):
                        custom.add(item["key"] + "-")
        custom_labels = {k for k in label_scope if k.startswith(tuple(custom))}
        cited = find_citation_keys(prose) - known_refs - custom_labels
        for key in sorted(cited):
            findings.append(
                Finding("error", f"{rel}: citation @{key} is not in the bibliography.")
            )
        broken_refs = find_crossref_keys(prose) - label_scope
        for key in sorted(broken_refs):
            findings.append(
                Finding(
                    "error", f"{rel}: cross-reference @{key} has no matching label."
                )
            )
        if not is_book:
            for label in sorted({x for x in labels if labels.count(x) > 1}):
                findings.append(
                    Finding(
                        "error", f"{rel}: label #{label} is defined more than once."
                    )
                )

    if is_book:
        for label in sorted({x for x in book_labels if book_labels.count(x) > 1}):
            findings.append(
                Finding(
                    "error",
                    f"{_rel(doc_dir, settings)}: label #{label} is defined more than "
                    "once across the book.",
                )
            )
        findings += _check_book_limits(settings, parsed_docs, variables)
    elif parsed_docs:
        main_doc = parsed_docs[_main_doc_index(parsed_docs, explicit_order)]
        findings += _check_limits(
            settings,
            main_doc.raw,
            main_doc.path,
            main_doc.meta,
            main_doc.labels,
            variables,
        )
    return findings


def _body_word_count(
    settings: Settings, raw: str, path: Path, variables: Mapping[str, Any]
) -> int:
    generated_dir = (settings.document_dir / "generated").resolve()
    expanded = expand_includes(
        raw,
        path.parent,
        doc_dir=settings.document_dir,
        _stack=frozenset({path.resolve()}),
        strip_html_comments=True,
        exclude_dir=generated_dir,
    )
    return count_words(_substitute_vars(expanded, variables))


def _check_book_limits(
    settings: Settings, docs: list[_ParsedDoc], variables: Mapping[str, Any]
) -> list[Finding]:
    findings = []
    book_rel = _rel(settings.document_dir, settings)
    if settings.max_words is not None:
        words = sum(_body_word_count(settings, d.raw, d.path, variables) for d in docs)
        if words > settings.max_words:
            findings.append(
                Finding(
                    "warning",
                    f"{book_rel}: about {words} words across the book, over the "
                    f"limit of {settings.max_words}.",
                )
            )
    if settings.max_abstract_words is not None:
        for d in docs:
            abstract = d.meta.get("abstract")
            if isinstance(abstract, str):
                words = count_words(_substitute_vars(abstract, variables))
                if words > settings.max_abstract_words:
                    findings.append(
                        Finding(
                            "warning",
                            f"{d.rel}: abstract has about {words} words, over the "
                            f"limit of {settings.max_abstract_words}.",
                        )
                    )
    items = {x for d in docs for x in d.labels if x.startswith(("fig-", "tbl-"))}
    if (
        settings.max_display_items is not None
        and len(items) > settings.max_display_items
    ):
        findings.append(
            Finding(
                "warning",
                f"{book_rel}: {len(items)} display items (figures plus tables) "
                f"across the book, over the limit of {settings.max_display_items}.",
            )
        )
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
        words = _body_word_count(settings, raw, path, variables)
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
        orphans = _unowned_outputs(settings)
        outdated, missing, not_found = [], [], []
        interactive, altered = [], []
        for notebook in settings.notebooks:
            name = notebook_name(notebook)
            if not notebook.is_file():
                not_found.append(name)
                continue
            reasons = stale_reasons(notebook, settings, variables)
            if reasons == ["missing"]:
                missing.append(name)
                continue
            if reasons == [INTERACTIVE]:
                interactive.append(name)
            elif reasons:
                outdated.append(name)
            if altered_outputs(name, settings, variables):
                altered.append(name)
    except Exception as error:  # never break a render
        print(f"Note: freshness check skipped ({error})")
        return 0
    parts = []
    if outdated:
        parts.append(f"outputs of {', '.join(outdated)} are older than the analysis")
    if missing:
        parts.append(f"outputs of {', '.join(missing)} are missing")
    if interactive:
        parts.append(f"outputs of {', '.join(interactive)} are from an interactive run")
    if altered:
        parts.append(f"outputs of {', '.join(altered)} were changed by hand")
    if not_found:
        parts.append(f"listed notebook(s) {', '.join(not_found)} do not exist")
    if orphans:
        parts.append(f"no listed notebook owns {', '.join(orphans)}")
    if parts:
        suffix = (
            "; run: uv run doc-compute --outdated"
            if (outdated or missing or interactive or altered)
            else " (check [tool.doc-check] in pyproject.toml)"
        )
        print(f"Warning: {'; '.join(parts)}{suffix}")
    return 0


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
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
