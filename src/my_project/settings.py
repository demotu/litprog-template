"""Project settings, read from the `[tool.doc-check]` table of pyproject.toml.

Every setting has a default, so the table is optional:

    [tool.doc-check]
    document = "document"
    notebooks = ["notebooks/analysis.py", ...]
    package = "src/my_project"
    max-words = 3000
    max-abstract-words = 150
    max-display-items = 6

`document` is the Quarto project folder, `notebooks` lists the notebooks that
publish results, and `package` is the code whose changes outdate them. The
max-* limits are optional and only produce warnings.
"""

import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]*")
RESERVED_NAMES = frozenset({"provenance"})
DEFAULT_NOTEBOOKS = ("notebooks/analysis.py", "notebooks/supplementary.py")


@dataclass(frozen=True)
class Settings:
    root: Path
    document_dir: Path
    notebooks: tuple[Path, ...]
    package_dir: Path
    project_name: str
    max_words: int | None = None
    max_abstract_words: int | None = None
    max_display_items: int | None = None


def normalize_package_name(name: str) -> str:
    """PEP 503 normalized distribution name, matching uv.lock entries."""
    return re.sub(r"[-_.]+", "-", name).lower()


def find_root(start: Path | None = None) -> Path:
    """The closest folder at or above `start` (default: cwd) with a pyproject.toml."""
    start = (start or Path.cwd()).resolve()
    for folder in (start, *start.parents):
        if (folder / "pyproject.toml").is_file():
            return folder
    raise FileNotFoundError(f"No pyproject.toml found in {start} or its parents.")


def _expect_str(value: Any, key: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"[tool.doc-check] {key} must be a string.")
    return value


def _expect_optional_int(value: Any, key: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"[tool.doc-check] {key} must be a non-negative integer.")
    return value


def load_settings(root: Path | None = None) -> Settings:
    """Read the settings of the project at `root` (default: found from cwd)."""
    root = (root or find_root()).resolve()
    with (root / "pyproject.toml").open("rb") as f:
        data = tomllib.load(f)
    project = data.get("project", {})
    if not isinstance(project, dict):
        raise ValueError("[project] in pyproject.toml must be a table.")
    project_name = _expect_str(project.get("name", root.name), "project.name")
    tools = data.get("tool", {})
    if not isinstance(tools, dict):
        raise ValueError("[tool] in pyproject.toml must be a table.")
    tool = tools.get("doc-check", {})
    if not isinstance(tool, dict):
        raise ValueError("[tool.doc-check] in pyproject.toml must be a table.")
    document = _expect_str(tool.get("document", "document"), "document")
    package = _expect_str(
        tool.get("package", f"src/{project_name.replace('-', '_')}"), "package"
    )
    raw_notebooks = tool.get("notebooks", DEFAULT_NOTEBOOKS)
    if isinstance(raw_notebooks, str) or not isinstance(raw_notebooks, list | tuple):
        raise ValueError(
            "[tool.doc-check] notebooks must be a list of paths, "
            'e.g. ["notebooks/analysis.py"].'
        )
    notebooks: list[Path] = []
    seen_names: dict[str, str] = {}
    for nb in raw_notebooks:
        nb_str = _expect_str(nb, "notebooks entry")
        nb_path = root / nb_str
        name = notebook_name(nb_path)
        if name in seen_names:
            raise ValueError(
                f"Duplicate notebook name {name!r} in [tool.doc-check] notebooks: "
                f"{seen_names[name]} and {nb_str}."
            )
        seen_names[name] = nb_str
        notebooks.append(nb_path)
    return Settings(
        root=root,
        document_dir=root / document,
        notebooks=tuple(notebooks),
        package_dir=root / package,
        project_name=project_name,
        max_words=_expect_optional_int(tool.get("max-words"), "max-words"),
        max_abstract_words=_expect_optional_int(
            tool.get("max-abstract-words"), "max-abstract-words"
        ),
        max_display_items=_expect_optional_int(
            tool.get("max-display-items"), "max-display-items"
        ),
    )


def notebook_name(path: Path) -> str:
    """A notebook's name: its file stem, which must be a lowercase identifier."""
    name = Path(path).stem
    if not NAME_PATTERN.fullmatch(name) or name in RESERVED_NAMES:
        raise ValueError(
            f"Notebook name {name!r} is not allowed: use lowercase letters, digits "
            "and underscores, starting with a letter (and not 'provenance')."
        )
    if name in sys.stdlib_module_names:
        raise ValueError(
            f"Notebook name {name!r} is not allowed: Python has a module with this "
            f"name, which the notebook would hide. Try '{name}_analysis'."
        )
    return name
