"""Project settings, read from the `[tool.doc-check]` table of pyproject.toml.

Every setting has a default, so the table is optional:

    [tool.doc-check]
    document = "document"                       # the Quarto project folder
    notebooks = ["notebooks/analysis.py", ...]  # notebooks that publish results
    package = "src/my_project"                  # code whose changes outdate results
    max-words = 3000                            # optional limits (warnings)
    max-abstract-words = 150
    max-display-items = 6
"""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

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


def find_root(start: Path | None = None) -> Path:
    """The closest folder at or above `start` (default: cwd) with a pyproject.toml."""
    start = (start or Path.cwd()).resolve()
    for folder in (start, *start.parents):
        if (folder / "pyproject.toml").is_file():
            return folder
    raise FileNotFoundError(f"No pyproject.toml found in {start} or its parents.")


def load_settings(root: Path | None = None) -> Settings:
    """Read the settings of the project at `root` (default: found from cwd)."""
    root = (root or find_root()).resolve()
    with (root / "pyproject.toml").open("rb") as f:
        data = tomllib.load(f)
    project_name = data.get("project", {}).get("name", root.name)
    tool = data.get("tool", {}).get("doc-check", {})
    package = tool.get("package", f"src/{project_name.replace('-', '_')}")
    return Settings(
        root=root,
        document_dir=root / tool.get("document", "document"),
        notebooks=tuple(root / nb for nb in tool.get("notebooks", DEFAULT_NOTEBOOKS)),
        package_dir=root / package,
        project_name=project_name,
        max_words=tool.get("max-words"),
        max_abstract_words=tool.get("max-abstract-words"),
        max_display_items=tool.get("max-display-items"),
    )


def notebook_name(path: Path) -> str:
    """A notebook's name: its file stem, which must be a lowercase identifier."""
    name = Path(path).stem
    if not NAME_PATTERN.fullmatch(name) or name in RESERVED_NAMES:
        raise ValueError(
            f"Notebook name {name!r} is not allowed: use lowercase letters, digits "
            "and underscores, starting with a letter (and not 'provenance')."
        )
    return name
