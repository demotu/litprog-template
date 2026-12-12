"""Project folders, built with pathlib so they work on macOS, Linux and Windows.

Use these constants instead of hard-coded or relative paths: notebooks run from
different working directories, but these always point to the same place.
"""

import tomllib
from pathlib import Path

# src/my_project/paths.py -> parents[2] is the project root.
# This relies on the editable install that `uv sync` sets up.
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _configured_document_dir() -> Path:
    pyproject = PROJECT_ROOT / "pyproject.toml"
    if pyproject.is_file():
        try:
            with pyproject.open("rb") as f:
                doc = (
                    tomllib.load(f).get("tool", {}).get("doc-check", {}).get("document")
                )
            if isinstance(doc, str):
                return PROJECT_ROOT / doc
        except (OSError, tomllib.TOMLDecodeError, AttributeError):
            pass
    return PROJECT_ROOT / "document"


DATA_RAW = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED = PROJECT_ROOT / "data" / "processed"
NOTEBOOKS_DIR = PROJECT_ROOT / "notebooks"
DOCUMENT_DIR = _configured_document_dir()
GENERATED_DIR = DOCUMENT_DIR / "generated"
