"""Project folders, built with pathlib so they work on macOS, Linux and Windows.

Use these constants instead of hard-coded or relative paths: notebooks run from
different working directories, but these always point to the same place.
"""

from pathlib import Path

# src/my_project/paths.py -> parents[2] is the project root.
# This relies on the editable install that `uv sync` sets up.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_RAW = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED = PROJECT_ROOT / "data" / "processed"
NOTEBOOKS_DIR = PROJECT_ROOT / "notebooks"
DOCUMENT_DIR = PROJECT_ROOT / "document"
GENERATED_DIR = DOCUMENT_DIR / "generated"
