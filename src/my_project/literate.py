"""Literate-programming helpers: notebooks publish results, Quarto typesets them.

A notebook ends with one call to `export(...)`, which writes its variables,
tables and figures into the Quarto project, together with the hashes
("provenance") that tell whether those outputs are still up to date.
"""

import hashlib
import json
import math
import os
import re
import shutil
import tomllib
import uuid
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from numbers import Integral
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import yaml
from filelock import FileLock

from my_project.settings import (
    NAME_PATTERN,
    Settings,
    find_root,
    load_settings,
    normalize_package_name,
    notebook_name,
)

HASH_LENGTH = 16
_HASH_CHUNK_SIZE = 65536
_NEWLINE_RE = re.compile(r"\r\n|\r|\n")

# Modules whose changes cannot alter results, so they don't outdate outputs.
NON_RESULT_MODULES = ("check.py", "compute.py")

RUN_VARIABLE = "DOC_COMPUTE_RUN"  # environment variable set by doc-compute
INTERACTIVE = "interactive"  # marks outputs exported outside doc-compute
MANIFEST_NAME = "hashes.json"  # in generated/<notebook>/


# --- Hashes and freshness --------------------------------------------------


def content_hash(data: bytes) -> str:
    """SHA-256 of `data` with Windows line endings normalized, shortened."""
    normalized = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(normalized).hexdigest()[:HASH_LENGTH]


def file_hash(path: Path) -> str:
    """Streamed SHA-256 of `path`, matching `content_hash` in constant memory."""
    digest = hashlib.sha256()
    pending_cr = False
    with Path(path).open("rb") as f:
        while chunk := f.read(_HASH_CHUNK_SIZE):
            if pending_cr:
                if chunk.startswith(b"\n"):
                    digest.update(b"\n")
                    chunk = chunk[1:]
                else:
                    digest.update(b"\r")
                pending_cr = False
            if chunk.endswith(b"\r"):
                pending_cr = True
                chunk = chunk[:-1]
            digest.update(chunk.replace(b"\r\n", b"\n"))
    if pending_cr:
        digest.update(b"\r")
    return digest.hexdigest()[:HASH_LENGTH]


def code_hash(package_dir: Path, exclude: Iterable[str] = NON_RESULT_MODULES) -> str:
    """One hash over the package's Python files that can change results."""
    if not package_dir.is_dir():
        raise FileNotFoundError(f"Package directory {package_dir} does not exist.")
    excluded = {Path(item).as_posix() for item in exclude}
    digest = hashlib.sha256()
    # Sorted as POSIX strings: Windows would sort Path objects ignoring case.
    files = sorted(
        package_dir.rglob("*.py"), key=lambda p: p.relative_to(package_dir).as_posix()
    )
    for path in files:
        rel = path.relative_to(package_dir).as_posix()
        if rel in excluded or "__pycache__" in path.parts:
            continue
        digest.update(rel.encode())
        digest.update(b"\0" + file_hash(path).encode() + b"\0")
    return digest.hexdigest()[:HASH_LENGTH]


def dependencies_hash(lockfile: Path, project_name: str) -> str:
    """Hash of the runtime libraries (name==version) the project depends on.

    Follows the project's `dependencies` in uv.lock, and theirs, but not the
    dev group: upgrading a tool such as Ruff or pytest changes no results.
    """
    with Path(lockfile).open("rb") as f:
        packages = tomllib.load(f).get("package", [])
    by_name: dict[str, list[dict[str, Any]]] = {}
    for package in packages:
        by_name.setdefault(normalize_package_name(package["name"]), []).append(package)

    seen: set[str] = set()
    pinned: set[str] = set()
    root_name = normalize_package_name(project_name)
    queue = [entry for p in by_name.get(root_name, []) for entry in _deps(p, ())]
    while queue:
        entry = queue.pop()
        dep_name = normalize_package_name(entry["name"])
        extras = sorted(entry.get("extra", []))
        key = f"{dep_name}[{','.join(extras)}]"
        if key in seen:
            continue
        seen.add(key)
        for package in by_name.get(dep_name, []):
            pinned.add(f"{package['name']}=={package.get('version', '')}")
            queue.extend(_deps(package, extras))
    return content_hash("\n".join(sorted(pinned)).encode())


def _deps(package: Mapping[str, Any], extras: Iterable[str]) -> list[dict[str, Any]]:
    entries = list(package.get("dependencies", []))
    optional = package.get("optional-dependencies", {})
    for extra in extras:
        entries.extend(optional.get(extra, []))
    return entries


def _relative(path: Path, root: Path) -> str:
    """The path relative to the project root, or absolute if it is outside.

    Symbolic links are kept as written first, so data/raw linked to a shared
    drive still records as data/raw/... even if the workspace root itself sits
    under a symlinked parent (e.g. /tmp -> /private/tmp on macOS).
    """
    resolved_root = root.resolve()
    abs_path = Path(os.path.abspath(path))
    if abs_path.is_relative_to(resolved_root):
        return abs_path.relative_to(resolved_root).as_posix()
    for parent in abs_path.parents:
        try:
            if parent.resolve() == resolved_root:
                return abs_path.relative_to(parent).as_posix()
        except OSError:
            continue
    resolved = Path(path).resolve()
    if resolved.is_relative_to(resolved_root):
        return resolved.relative_to(resolved_root).as_posix()
    return resolved.as_posix()


def _input_hashes(paths: Iterable[Path], root: Path) -> dict[str, str]:
    return {
        _relative(path, root): file_hash(path)
        for path in sorted(paths, key=lambda p: _relative(p, root))
    }


def provenance(
    notebook: Path, settings: Settings, inputs: Iterable[Path] = ()
) -> dict[str, Any]:
    """What produced a notebook's outputs, recorded as hashes."""
    return {
        "notebook": _relative(notebook, settings.root),
        "notebook_sha256": file_hash(notebook),
        "code_sha256": code_hash(settings.package_dir),
        "dependencies_sha256": dependencies_hash(
            settings.root / "uv.lock", settings.project_name
        ),
        "inputs": _input_hashes(inputs, settings.root),
    }


def stale_reasons(
    notebook: Path, settings: Settings, variables: Mapping[str, Any]
) -> list[str]:
    """Why a notebook's outputs are outdated; an empty list means up to date.

    ["missing"] means no outputs yet, and ["interactive"] outputs exported
    outside doc-compute, which cannot be verified.

    Only the notebook, the package code and the library versions count. Input
    data is checked by doc-check alone (a warning, or an error with --strict),
    so previews and `doc-compute --outdated` stay fast.
    """
    group = variables.get(notebook_name(notebook))
    recorded = group.get("provenance") if isinstance(group, Mapping) else None
    if not isinstance(recorded, Mapping):
        return ["missing"]
    if recorded.get("run") == INTERACTIVE:
        return [INTERACTIVE]
    current = provenance(notebook, settings)
    return [
        part
        for part in ("notebook", "code", "dependencies")
        if recorded.get(f"{part}_sha256") != current[f"{part}_sha256"]
        or (part == "notebook" and recorded.get("notebook") != current["notebook"])
    ]


def _group_hash(group: Mapping[str, Any]) -> str:
    """Bind the output directory to both the values and their provenance."""
    return content_hash(json.dumps(group, sort_keys=True).encode())


def _output_files(folder: Path) -> dict[str, Path]:
    """Published files by relative path, without the manifest and hidden files."""
    return {
        path.relative_to(folder).as_posix(): path
        for path in sorted(folder.rglob("*"))
        if path.is_file()
        and not path.name.startswith(".")
        and path != folder / MANIFEST_NAME
    }


def _write_manifest(folder: Path, group: Mapping[str, Any]) -> None:
    """Record the hashes of the published values and files.

    Kept beside the files, not in _variables.yml: figure files differ slightly
    between systems, and CI compares _variables.yml exactly.
    """
    manifest = {
        "group": _group_hash(group),
        "files": {rel: file_hash(p) for rel, p in _output_files(folder).items()},
    }
    (folder / MANIFEST_NAME).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def altered_outputs(
    name: str, settings: Settings, variables: Mapping[str, Any]
) -> list[str]:
    """Outputs of notebook `name` that are not what it published.

    Returns "group" and the relative paths of files that were edited, added or
    deleted; [MANIFEST_NAME] if the record itself is missing or unreadable.
    """
    folder = settings.document_dir / "generated" / name
    try:
        manifest = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
        digest, files = manifest["group"], dict(manifest["files"])
    except (OSError, ValueError, KeyError, TypeError):
        return [MANIFEST_NAME]
    altered = [] if digest == _group_hash(variables.get(name, {})) else ["group"]
    present = _output_files(folder)
    for rel in sorted(files.keys() | present.keys()):
        if rel not in present or files.get(rel) != file_hash(present[rel]):
            altered.append(rel)
    return altered


# --- Numbers, tables and figures -------------------------------------------


def configure_matplotlib() -> None:
    """Settings that make saved figures identical from one run to the next."""
    import matplotlib

    matplotlib.rcParams.update(
        {
            "svg.hashsalt": "literate-template",
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
        }
    )


def fmt(value: int | float, decimals: int = 0, thousands: bool = True) -> str:
    """Format a number as it should appear in print: fmt(8504) -> '8,504'."""
    if isinstance(value, bool):
        raise TypeError("fmt() expects a number, not a bool.")
    if isinstance(value, Integral):
        if decimals < 0:
            raise ValueError("decimals must be non-negative.")
        whole = f"{int(value):,}" if thousands else str(int(value))
        return whole + ("." + "0" * decimals if decimals else "")
    if not math.isfinite(value):
        raise ValueError(f"fmt() cannot format non-finite number {value!r}.")
    text = f"{value:,.{decimals}f}" if thousands else f"{value:.{decimals}f}"
    if text.startswith("-") and float(text.replace(",", "")) == 0:
        text = text[1:]
    return text


@dataclass(frozen=True)
class Table:
    """A table to publish: the data, its caption, and formatting for numbers.

    `decimals` is one number for all float columns, or a dict per column.
    Integer columns get no decimals unless the dict says otherwise.
    `thousands` controls comma grouping for numeric columns (bool or per-column dict).
    """

    data: Any
    caption: str
    decimals: int | Mapping[str, int] = 1
    thousands: bool | Mapping[str, bool] = True


def _clean_pipe_cell(text: str) -> str:
    # Decode punctuation as text *after* Markdown has parsed cell boundaries.
    # In particular an existing backslash must never cancel the pipe escape.
    text = _NEWLINE_RE.sub(" ", text)
    text = re.sub(r"""[\\&<>`*_~^$@{}\[\]!"']""", lambda m: f"&#{ord(m[0])};", text)
    return text.replace("|", "\\|")


def table_markdown(table: Table, label: str) -> str:
    """The table as a Quarto pipe table with its caption and label."""
    import pandas as pd
    from pandas.api.types import (
        is_bool_dtype,
        is_integer_dtype,
        is_numeric_dtype,
        is_scalar,
    )

    df = table.data
    columns = [_clean_pipe_cell(str(c)) for c in df.columns]
    # The index is not printed. Row numbers can go; labels must not vanish.
    if (
        df.index.name is not None
        or not is_integer_dtype(df.index)
        or not df.index.equals(pd.RangeIndex(len(df)))
    ):
        raise ValueError(
            f"The table {label} has labels in its index, which would not be "
            "printed; call reset_index() first (drop=True to discard them)."
        )
    formats = {}
    for col in df.columns:
        series = df[col]
        numeric = is_numeric_dtype(series) and not is_bool_dtype(series)
        default = 0 if is_integer_dtype(series) else 1
        if isinstance(table.decimals, Mapping):
            decimals = table.decimals.get(str(col), default)
        else:
            decimals = default if is_integer_dtype(series) else table.decimals
        if isinstance(table.thousands, Mapping):
            thousands = table.thousands.get(str(col), True)
        else:
            thousands = table.thousands
        formats[col] = (numeric, decimals, thousands)

    def cell(value: Any, col: Any) -> str:
        numeric, decimals, thousands = formats[col]
        if value is None or (is_scalar(value) and bool(pd.isna(value))):
            return ""
        text = fmt(value, decimals, thousands=thousands) if numeric else str(value)
        return _clean_pipe_cell(text)

    lines = [
        "| " + " | ".join(columns) + " |",
        "|" + "|".join("---:" if formats[c][0] else "---" for c in df.columns) + "|",
    ]
    for row in df.itertuples(index=False):
        cells = [cell(v, c) for v, c in zip(row, df.columns, strict=True)]
        lines.append("| " + " | ".join(cells) + " |")
    caption = _NEWLINE_RE.sub(" ", table.caption)
    lines += ["", f": {caption} {{#{label}}}"]
    return "\n".join(lines)


def write_table(table: Table, path: Path, label: str, header: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = f"<!-- {header} -->\n\n{table_markdown(table, label)}\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def write_figure(fig: Any, stem: Path, header: str = "") -> list[Path]:
    """Save `fig` as stem.svg, stem.pdf and stem.png, without dates."""
    stem.parent.mkdir(parents=True, exist_ok=True)
    paths = [stem.parent / f"{stem.name}.{ext}" for ext in ("svg", "pdf", "png")]
    _reset_layout(fig)
    fig.savefig(paths[0], metadata={"Date": None, "Description": header})
    _reset_layout(fig)
    fig.savefig(paths[1], metadata={"CreationDate": None, "Subject": header})
    _reset_layout(fig)
    fig.savefig(paths[2], dpi=200, metadata={"Description": header})
    return paths


def _reset_layout(fig: Any) -> None:
    """Put laid-out axes back on their grid before a save.

    A layout engine (layout="constrained") starts from the axes' current
    positions, so a figure already drawn once (as the marimo editor does to
    show it) would save slightly differently. Axes placed by hand are left alone.
    """
    if fig.get_layout_engine() is None:
        return
    for ax in fig.axes:
        if not ax.get_in_layout():
            continue
        spec = ax.get_subplotspec()
        if spec is not None:
            ax.set_position(spec.get_position(fig))
            ax.set_in_layout(True)  # set_position takes the axes out of the layout
        elif getattr(ax, "_colorbar", None) is not None:
            ax.set_position((0.0, 0.0, 1.0, 1.0))
            ax.set_in_layout(True)


# --- Publishing ------------------------------------------------------------

VARIABLES_HEADER = (
    "# AUTO-GENERATED by {notebooks}.\n"
    "# Do not edit by hand; rerun: uv run doc-compute\n\n"
)


class _Quoted(str):
    """Text always written in quotes.

    Quarto reads YAML 1.2, where unquoted text such as 1e-05 is a number and
    would print as 1.0e-5. PyYAML follows YAML 1.1 and leaves it unquoted.
    """


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(
    _Quoted,
    lambda dumper, text: dumper.represent_scalar(
        "tag:yaml.org,2002:str", str(text), style="'"
    ),
)


def _quoted(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: v if k == "provenance" else _quoted(v) for k, v in value.items()}
    return _Quoted(value) if isinstance(value, str) else value


def variables_path(settings: Settings) -> Path:
    return settings.document_dir / "_variables.yml"


def _valid_group(group: Any) -> bool:
    if not isinstance(group, dict):
        return False
    record = group.get("provenance", {})
    if not isinstance(record, dict) or not all(isinstance(k, str) for k in record):
        return False
    inputs = record.get("inputs", {})
    if not isinstance(inputs, dict):
        return False
    for path, digest in inputs.items():
        if not isinstance(path, str) or not path or "\0" in path:
            return False
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{16}", digest):
            return False
    try:
        _plain({k: v for k, v in group.items() if k != "provenance"})
    except (TypeError, ValueError, RecursionError):
        return False
    return all(isinstance(v, str) for k, v in record.items() if k != "inputs")


def read_variables(path: Path) -> dict[str, Any]:
    """The contents of _variables.yml; an empty dict if it doesn't exist yet."""
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except yaml.YAMLError:
        data = False
    if data is None:
        return {}
    # Every group (one per notebook) and its provenance must be mappings.
    valid = isinstance(data, dict) and all(
        isinstance(key, str) and NAME_PATTERN.fullmatch(key) and _valid_group(group)
        for key, group in data.items()
    )
    if not valid:
        raise ValueError(
            f"{path} is not a valid variables file. Delete it and run "
            "`uv run doc-compute` to recreate it."
        )
    return data


def _check_name(name: Any, what: str) -> None:
    if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name):
        raise ValueError(
            f"{what} {name!r} is not allowed: use lowercase letters, digits and "
            "underscores, starting with a letter."
        )


def _plain(values: Mapping[str, Any], where: str = "") -> dict[str, Any]:
    """Validate variables and return them as plain nested dicts."""
    result: dict[str, Any] = {}
    for key, value in values.items():
        _check_name(key, f"Variable name {where}")
        if isinstance(value, Mapping):
            result[key] = _plain(value, f"{where}{key}.")
        elif isinstance(value, bool) or not isinstance(value, str | int):
            raise TypeError(
                f"Variable {where}{key} is a {type(value).__name__}; give the text "
                "to print instead, e.g. fmt(x, 1)."
            )
        else:
            # Quarto can round YAML integers outside the exact binary64 range.
            result[key] = (
                str(value) if isinstance(value, int) and abs(value) >= 2**53 else value
            )
    return result


def _publish(staged: Path, target: Path, yaml_tmp: Path, path: Path) -> None:
    """Keep the old directory recoverable until the YAML replacement succeeds."""
    backup = target.with_name(f".{target.name}.{uuid.uuid4().hex}.bak")
    if target.exists():
        target.rename(backup)
    try:
        staged.rename(target)
        os.replace(yaml_tmp, path)
    except BaseException:
        if target.exists():
            target.rename(staged)
        if backup.exists():
            backup.rename(target)
        raise
    if backup.exists():
        shutil.rmtree(backup)


def _commit(settings: Settings, name: str, stage: Path, group: dict[str, Any]) -> None:
    path = variables_path(settings)
    out = settings.document_dir / "generated" / name
    staged = stage / "outputs"
    # Serialize only publication. Other notebooks can still compute and draw.
    with FileLock(path.parent / ".doc-export.lock", timeout=60):
        groups = read_variables(path)
        groups[name] = group
        ordered = {key: groups[key] for key in sorted(groups)}
        notebooks = ", ".join(
            group.get("provenance", {}).get("notebook", key)
            for key, group in ordered.items()
        )
        text = VARIABLES_HEADER.format(notebooks=notebooks)
        text += yaml.dump(
            _quoted(ordered), Dumper=_Dumper, sort_keys=False, allow_unicode=True
        )
        yaml_tmp = stage / path.name
        yaml_tmp.write_text(text, encoding="utf-8", newline="\n")
        out.parent.mkdir(parents=True, exist_ok=True)
        _publish(staged, out, yaml_tmp, path)

    print(
        f"Published {_relative(path, settings.root)} ({name}), "
        f"{_relative(out, settings.root)}/"
    )


@contextmanager
def staged_run(notebook: Path, settings: Settings) -> Iterator[dict[str, str]]:
    """Only the parent publishes, after the notebook exits successfully."""
    name = notebook_name(notebook)
    record = provenance(notebook, settings)
    settings.document_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=settings.document_dir, prefix=f".{name}-") as tmp:
        stage = Path(tmp)
        yield {RUN_VARIABLE: json.dumps({"stage": tmp, "record": record})}
        receipt = stage / "group.json"
        if not receipt.is_file() or (stage / "invalid").exists():
            raise ValueError(f"{name} must call export(__file__, ...) exactly once.")
        group = json.loads(receipt.read_text(encoding="utf-8"))
        _commit(settings, name, stage, group)


def export(
    notebook_file: str | Path,
    variables: Mapping[str, Any],
    tables: Mapping[str, Table] | None = None,
    figures: Mapping[str, Any] | None = None,
    inputs: Iterable[str | Path] = (),
    settings: Settings | None = None,
) -> Path:
    """Publish a notebook's results to the Quarto project. Call it once, last.

    - variables: nested dict of text values -> {{< var <notebook>.<key> >}}
    - tables: {"summary": Table(df, "Caption.")} -> generated/<notebook>/tables/
    - figures: {"timeseries": fig} -> generated/<notebook>/figures/ (svg, pdf, png)
    - inputs: data files the results depend on (their hashes are recorded)

    Outputs count as up to date only when doc-compute runs the notebook.
    Pass `__file__` as notebook_file. Returns generated/<notebook>/.
    """
    notebook = Path(notebook_file).resolve()
    name = notebook_name(notebook)
    settings = settings or load_settings(find_root(notebook.parent))
    if "provenance" in variables:
        raise ValueError("'provenance' is reserved; choose another variable name.")
    values = _plain(variables)
    for key in [*(tables or {}), *(figures or {})]:
        _check_name(key, "Table or figure name")
    path = variables_path(settings)
    read_variables(path)  # fail early before writing any files
    root = settings.root
    run = json.loads(os.environ.get(RUN_VARIABLE, "null"))
    out = settings.document_dir / "generated" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    workspace = (
        nullcontext(run["stage"])
        if run
        else TemporaryDirectory(dir=path.parent, prefix=f".{name}-")
    )
    with workspace as tmp:
        stage = Path(tmp)
        staged = stage / "outputs"
        source = _relative(notebook, root)
        if run:
            record = run["record"]
            if record["notebook"] != source or staged.exists():
                (stage / "invalid").touch()
                raise ValueError(
                    f"Expected exactly one export from {record['notebook']}."
                )
        else:
            record = {"notebook": source, "run": INTERACTIVE}
        staged.mkdir()
        record["inputs"] = _input_hashes((root / p for p in inputs), root)
        group = {**values, "provenance": record}
        header = (
            f"AUTO-GENERATED by {record['notebook']}. "
            f"Do not edit by hand; rerun: uv run doc-compute {name}"
        )
        for key, table in (tables or {}).items():
            write_table(
                table, staged / "tables" / f"tbl_{key}.qmd", f"tbl-{key}", header
            )
        for key, fig in (figures or {}).items():
            write_figure(fig, staged / "figures" / f"fig_{key}", header)

        _write_manifest(staged, group)
        if run:
            (stage / "group.json").write_text(json.dumps(group), encoding="utf-8")
        else:
            _commit(settings, name, stage, group)
            print(f"Interactive run; before you finish: uv run doc-compute {name}")
    return out
