"""Rename the template's placeholder name (my-project / my_project).

Run once, from the project root, right after copying the template:

    uv run --no-project python scripts/rename_project.py new-project-name

It also deletes the template's LICENSE (MIT No Attribution, so nothing has to
be kept) and CITATION.cff: your project starts without a license, and you
choose its own. The README's License and Citation sections, which describe the
template, go too. Files and sections you already replaced are left alone.

Then run `uv sync` and `uv run doc-compute` (the notebooks import the
package, so their outputs need recomputing). You can delete this script
afterwards.
"""

import hashlib
import keyword
import os
import re
import sys
import tomllib
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

OLD_NAME = "my-project"  # distribution name, in pyproject.toml and docs
OLD_PACKAGE = "my_project"  # import name, the folder under src/
TEMPLATE_LICENSE = "MIT No Attribution"  # first line of the template's LICENSE
TEMPLATE_REPOSITORY = "https://github.com/demotu/litprog-template"
# Delete only exact template copies, allowing checkout line-ending differences.
TEMPLATE_FILES = {
    "LICENSE": "171904bd4847a0b7270638b512dddcb5d92914f6dd4ef85a2e742aa80b34e751",
    "CITATION.cff": "22773f045d421f0164fd99ecefd1d0b088e67d3ed761b5407cfb182e8b05eee5",
}
TEMPLATE_SECTIONS = {
    "License": "7483ad469bb3720f60b79699d9553ad540a51ae972f4f4ec5f09915681bacf39",
    "Citation": "1f1a339a9d1d1e7b7cbadf608b84ea8737fb7ae1e7e47e002c46bbfda9442b0d",
}
# Keep unrelated files, raw data and previously published results out of scope.
TEMPLATE_PATHS = (
    "AGENTS.md",
    "README.md",
    "pyproject.toml",
    "uv.lock",
    "notebooks/analysis.py",
    "notebooks/supplementary.py",
    *(
        f"src/{OLD_PACKAGE}/{module}.py"
        for module in (
            "__init__",
            "analysis",
            "check",
            "compute",
            "literate",
            "paths",
            "plots",
            "settings",
        )
    ),
    *(
        f"tests/{module}.py"
        for module in (
            "conftest",
            "test_analysis",
            "test_check_rules",
            "test_check_scan",
            "test_compute",
            "test_export",
            "test_hook",
            "test_provenance",
            "test_settings",
            "test_writers",
        )
    ),
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def remove_template_sections(text: str) -> str:
    """Remove whole, unchanged sections. Keep user additions with their heading."""

    def remove(match: re.Match[str]) -> str:
        section = match[0].rstrip("\n").encode()
        return "" if digest(section) == TEMPLATE_SECTIONS[match[1]] else match[0]

    return re.sub(
        r"^## (License|Citation)\n.*?(?=^## |\Z)", remove, text, flags=re.M | re.S
    )


def plan_changes(root: Path, name: str, package: str) -> dict[Path, bytes | None]:
    changes = {}
    for relative in (*TEMPLATE_PATHS, *TEMPLATE_FILES):
        path = root / relative
        if path.resolve() != path:
            sys.exit(f"Refusing to edit a linked template path: {relative}")
        if not path.exists():
            continue
        data = path.read_bytes()
        if relative in TEMPLATE_FILES:
            if digest(data) == TEMPLATE_FILES[relative]:
                changes[path] = None
            continue
        text = data.decode("utf-8")
        if relative == "README.md":
            text = remove_template_sections(text.replace("\r\n", "\n"))
        updated = text.replace(OLD_PACKAGE, package).replace(OLD_NAME, name).encode()
        if updated != data:
            changes[path] = updated
    return changes


def apply_changes(old: Path, new: Path, changes: dict[Path, bytes | None]) -> None:
    """Keep originals on the same filesystem until the last move succeeds."""
    with TemporaryDirectory(dir=old.parent.parent, prefix=".rename-") as tmp:
        with ExitStack() as rollback:
            for i, (path, data) in enumerate(changes.items()):
                backup = Path(tmp) / str(i)
                os.replace(path, backup)
                rollback.callback(os.replace, backup, path)
                if data is not None:
                    path.write_bytes(data)
                    path.chmod(backup.stat().st_mode)
            old.rename(new)
            rollback.pop_all()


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
    old_dir = root / "src" / OLD_PACKAGE
    new_dir = old_dir.with_name(new_package)
    if not old_dir.is_dir():
        sys.exit(f"{old_dir} not found: has the project already been renamed?")
    if old_dir.resolve() != old_dir or new_dir.exists() or new_dir.is_symlink():
        sys.exit(f"Cannot rename {old_dir} to {new_dir}: linked or occupied path.")

    reserved = set(sys.stdlib_module_names) | {"yaml", "dateutil"}
    reserved.update(p.stem for p in (root / "notebooks").glob("*.py"))
    lock = root / "uv.lock"
    if lock.is_file() and not lock.is_symlink():
        with lock.open("rb") as stream:
            for entry in tomllib.load(stream).get("package", []):
                reserved.add(entry["name"].replace("-", "_"))
    if new_package in reserved:
        sys.exit(f"Invalid name {new_name!r}: conflicts with a notebook or module.")

    changes = plan_changes(root, new_name, new_package)
    apply_changes(old_dir, new_dir, changes)
    for path, data in changes.items():
        action = "removed" if data is None else "updated"
        print(f"{action}  {path.relative_to(root).as_posix()}")
    print(f"renamed  src/{OLD_PACKAGE} -> src/{new_package}")
    print("\nNext: run `uv sync`, then `uv run doc-compute`.")
    print("Choose a license for your project, if any: https://choosealicense.com")


if __name__ == "__main__":
    main()
