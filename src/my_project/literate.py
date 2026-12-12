"""Literate-programming helpers: notebooks publish results, Quarto typesets them.

A notebook ends with one call to `export(...)`, which writes its variables,
tables and figures into the Quarto project, together with the hashes
("provenance") that tell whether those outputs are still up to date.
"""

import hashlib
import os
import shutil
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pandas.api.types import is_bool_dtype, is_integer_dtype, is_numeric_dtype

from my_project.settings import (
    NAME_PATTERN,
    Settings,
    find_root,
    load_settings,
    notebook_name,
)

HASH_LENGTH = 16

# Modules whose changes cannot alter results, so they don't outdate outputs.
NON_RESULT_MODULES = ("check.py", "compute.py")


# --- Hashes and freshness --------------------------------------------------


def content_hash(data: bytes) -> str:
    """SHA-256 of `data` with Windows line endings normalized, shortened."""
    normalized = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(normalized).hexdigest()[:HASH_LENGTH]


def file_hash(path: Path) -> str:
    return content_hash(Path(path).read_bytes())


def code_hash(package_dir: Path, exclude: Iterable[str] = NON_RESULT_MODULES) -> str:
    """One hash over the package's Python files that can change results."""
    excluded = set(exclude)
    digest = hashlib.sha256()
    # Sorted as POSIX strings: Windows would sort Path objects ignoring case.
    files = sorted(
        package_dir.rglob("*.py"), key=lambda p: p.relative_to(package_dir).as_posix()
    )
    for path in files:
        if path.name in excluded or "__pycache__" in path.parts:
            continue
        digest.update(path.relative_to(package_dir).as_posix().encode())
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
        by_name.setdefault(package["name"], []).append(package)

    seen: set[str] = set()
    pinned: set[str] = set()
    queue = [entry for p in by_name.get(project_name, []) for entry in _deps(p, ())]
    while queue:
        entry = queue.pop()
        key = f"{entry['name']}[{','.join(entry.get('extra', []))}]"
        if key in seen:
            continue
        seen.add(key)
        for package in by_name.get(entry["name"], []):
            pinned.add(f"{package['name']}=={package.get('version', '')}")
            queue.extend(_deps(package, entry.get("extra", [])))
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
    drive still records as data/raw/...
    """
    for candidate in (Path(os.path.abspath(path)), Path(path).resolve()):
        if candidate.is_relative_to(root):
            return candidate.relative_to(root).as_posix()
    return Path(path).resolve().as_posix()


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
        "inputs": {
            _relative(path, settings.root): file_hash(path)
            for path in sorted(inputs, key=lambda p: _relative(p, settings.root))
        },
    }


def stale_reasons(
    notebook: Path, settings: Settings, variables: Mapping[str, Any]
) -> list[str]:
    """Why a notebook's outputs are outdated; an empty list means up to date."""
    group = variables.get(notebook_name(notebook))
    recorded = group.get("provenance") if isinstance(group, Mapping) else None
    if not isinstance(recorded, Mapping):
        return ["missing"]
    current = provenance(notebook, settings)
    return [
        part
        for part in ("notebook", "code", "dependencies")
        if recorded.get(f"{part}_sha256") != current[f"{part}_sha256"]
    ]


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
    text = f"{value:,.{decimals}f}" if thousands else f"{value:.{decimals}f}"
    if text.startswith("-") and float(text.replace(",", "")) == 0:
        text = text[1:]
    return text


@dataclass(frozen=True)
class Table:
    """A table to publish: the data, its caption, and decimals for numbers.

    `decimals` is one number for all float columns, or a dict per column.
    Integer columns get no decimals unless the dict says otherwise.
    """

    data: Any
    caption: str
    decimals: int | Mapping[str, int] = 1


def table_markdown(table: Table, label: str) -> str:
    """The table as a Quarto pipe table with its caption and label."""
    df = table.data
    columns = [str(c) for c in df.columns]
    formats = {}
    for col in df.columns:
        series = df[col]
        numeric = is_numeric_dtype(series) and not is_bool_dtype(series)
        default = 0 if is_integer_dtype(series) else 1
        if isinstance(table.decimals, Mapping):
            decimals = table.decimals.get(str(col), default)
        else:
            decimals = default if is_integer_dtype(series) else table.decimals
        formats[col] = (numeric, decimals)

    def cell(value: Any, col: Any) -> str:
        numeric, decimals = formats[col]
        if value is None or (numeric and value != value):  # missing value
            return ""
        text = fmt(value, decimals) if numeric else str(value)
        return text.replace("|", "\\|")

    lines = [
        "| " + " | ".join(columns) + " |",
        "|" + "|".join("---:" if formats[c][0] else "---" for c in df.columns) + "|",
    ]
    for row in df.itertuples(index=False):
        cells = [cell(v, c) for v, c in zip(row, df.columns, strict=True)]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", f": {table.caption} {{#{label}}}"]
    return "\n".join(lines)


def write_table(table: Table, path: Path, label: str, header: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = f"<!-- {header} -->\n\n{table_markdown(table, label)}\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def write_figure(fig: Any, stem: Path) -> list[Path]:
    """Save `fig` as stem.svg, stem.pdf and stem.png, without dates."""
    stem.parent.mkdir(parents=True, exist_ok=True)
    paths = [stem.parent / f"{stem.name}.{ext}" for ext in ("svg", "pdf", "png")]
    _reset_layout(fig)
    fig.savefig(paths[0], metadata={"Date": None})
    _reset_layout(fig)
    fig.savefig(paths[1], metadata={"CreationDate": None})
    _reset_layout(fig)
    fig.savefig(paths[2], dpi=200)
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
        spec = ax.get_subplotspec()
        if spec is None or not ax.get_in_layout():
            continue
        ax.set_position(spec.get_position(fig))
        ax.set_in_layout(True)  # set_position takes the axes out of the layout


# --- Publishing ------------------------------------------------------------

VARIABLES_HEADER = (
    "# AUTO-GENERATED by the notebooks in [tool.doc-check] (pyproject.toml).\n"
    "# Do not edit by hand; rerun: uv run doc-compute\n\n"
)


def variables_path(settings: Settings) -> Path:
    return settings.document_dir / "_variables.yml"


def read_variables(path: Path) -> dict[str, Any]:
    """The contents of _variables.yml; an empty dict if it doesn't exist yet."""
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        data = False
    if data is None:
        return {}
    # Every group (one per notebook) and its provenance must be mappings.
    valid = isinstance(data, dict) and all(
        isinstance(group, dict)
        and isinstance(group.get("provenance", {}), dict)
        and isinstance(group.get("provenance", {}).get("inputs", {}), dict)
        for group in data.values()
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
            result[key] = value
    return result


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
    groups = read_variables(path)  # fails before any file is touched
    root = settings.root
    record = provenance(
        notebook, settings, [p if Path(p).is_absolute() else root / p for p in inputs]
    )

    out = settings.document_dir / "generated" / name
    if out.exists():
        shutil.rmtree(out)
    header = (
        f"AUTO-GENERATED by {record['notebook']}. "
        f"Do not edit by hand; rerun: uv run doc-compute {name}"
    )
    for key, table in (tables or {}).items():
        write_table(table, out / "tables" / f"tbl_{key}.qmd", f"tbl-{key}", header)
    for key, fig in (figures or {}).items():
        write_figure(fig, out / "figures" / f"fig_{key}")

    groups[name] = {**values, "provenance": record}
    ordered = {key: groups[key] for key in sorted(groups)}
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(ordered, sort_keys=False, allow_unicode=True)
    path.write_text(VARIABLES_HEADER + text, encoding="utf-8", newline="\n")
    return out
