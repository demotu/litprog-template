"""Rename the template's placeholder name (my-project / my_project).

Run once, from the project root, right after copying the template:

    uv run --no-project python scripts/rename_project.py new-project-name

It also deletes the template's LICENSE (MIT No Attribution, so nothing has to
be kept) and CITATION.cff: your project starts without a license, and you
choose its own. Files you already replaced are left alone.

Then run `uv sync` and `uv run doc-compute` (the notebooks import the
package, so their outputs need recomputing). You can delete this script
afterwards.
"""

import keyword
import re
import sys
from pathlib import Path

OLD_NAME = "my-project"  # distribution name, in pyproject.toml and docs
OLD_PACKAGE = "my_project"  # import name, the folder under src/
TEMPLATE_LICENSE = "MIT No Attribution"  # first line of the template's LICENSE
TEMPLATE_REPOSITORY = "https://github.com/demotu/litprog-template"

SKIP_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".quarto",
    "_build",
    "__marimo__",
}
TEXT_SUFFIXES = {".py", ".toml", ".lock", ".md", ".qmd", ".yml", ".yaml", ".json"}


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)

    new_name = sys.argv[1].strip().lower().replace("_", "-")
    if (
        not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", new_name)
        or len(new_name) < 2
    ):
        sys.exit(
            f"Invalid name {new_name!r}: use at least two lowercase letters, digits "
            "and single hyphens, starting with a letter."
        )
    if new_name == OLD_NAME:
        sys.exit(f"Project is already named {OLD_NAME!r}; choose a different name.")
    new_package = new_name.replace("-", "_")
    if re.fullmatch(r"con|prn|aux|nul|(?:com|lpt)[1-9]", new_package):
        sys.exit(f"Invalid name {new_name!r}: reserved by Windows.")
    if keyword.iskeyword(new_package):
        sys.exit(
            f"Invalid name {new_name!r}: {new_package!r} is a Python keyword "
            "and cannot be used as a package name."
        )

    root = Path(__file__).resolve().parents[1]
    this_script = Path(__file__).resolve()
    old_dir = root / "src" / OLD_PACKAGE
    if not old_dir.is_dir():
        sys.exit(f"{old_dir} not found: has the project already been renamed?")

    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part in SKIP_DIRS for part in relative.parts):
            continue
        if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
            continue
        if path.resolve() == this_script:
            continue
        text = path.read_text(encoding="utf-8")
        new_text = text.replace(OLD_PACKAGE, new_package).replace(OLD_NAME, new_name)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8", newline="\n")
            print(f"updated  {relative.as_posix()}")

    old_dir.rename(root / "src" / new_package)
    print(f"renamed  src/{OLD_PACKAGE} -> src/{new_package}")

    license_file = root / "LICENSE"
    if license_file.is_file():
        first_line = license_file.read_text(encoding="utf-8").partition("\n")[0]
        if first_line.strip() == TEMPLATE_LICENSE:
            license_file.unlink()
            print("removed  LICENSE (the template's; your project has no license yet)")

    citation_file = root / "CITATION.cff"
    if citation_file.is_file():
        if TEMPLATE_REPOSITORY in citation_file.read_text(encoding="utf-8"):
            citation_file.unlink()
            print("removed  CITATION.cff (it cites the template, not your project)")

    print("\nNext: run `uv sync`, then `uv run doc-compute`.")
    print("Choose a license for your project, if any: https://choosealicense.com")


if __name__ == "__main__":
    main()
