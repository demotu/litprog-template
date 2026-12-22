"""`uv run doc-compute`: run the notebooks that publish results to the document.

    uv run doc-compute                 # every notebook, in the configured order
    uv run doc-compute analysis        # only notebooks/analysis.py
    uv run doc-compute --outdated      # only notebooks whose outputs are outdated

Each notebook runs as a plain Python script, from the project root, and stops
the run at the first failure. Configure the list in pyproject.toml under
[tool.doc-check] notebooks.
"""

import argparse
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from my_project.literate import (
    altered_outputs,
    read_variables,
    staged_run,
    stale_reasons,
    variables_path,
)
from my_project.settings import (
    Settings,
    load_settings,
    notebook_name,
)


class ComputeError(RuntimeError):
    """A notebook failed."""


def select_notebooks(
    settings: Settings, names: Sequence[str] = (), outdated_only: bool = False
) -> list[Path]:
    """The notebooks to run, in the configured order."""
    by_name = {notebook_name(nb): nb for nb in settings.notebooks}
    unknown = [name for name in names if name not in by_name]
    if unknown:
        raise ValueError(
            f"Unknown notebook {', '.join(unknown)}; choose from: {', '.join(by_name)}"
        )
    selected = [nb for name, nb in by_name.items() if not names or name in names]
    missing = [
        nb.relative_to(settings.root).as_posix() for nb in selected if not nb.is_file()
    ]
    if missing:
        raise FileNotFoundError(f"Listed notebook(s) not found: {', '.join(missing)}")
    if outdated_only:
        variables = read_variables(variables_path(settings))
        selected = [
            nb
            for nb in selected
            if stale_reasons(nb, settings, variables)
            or altered_outputs(notebook_name(nb), settings, variables)
        ]
    return selected


def run_notebooks(settings: Settings, notebooks: Sequence[Path]) -> None:
    for notebook in notebooks:
        relative = notebook.relative_to(settings.root).as_posix()
        print(f"==> Running {relative}", flush=True)
        with staged_run(notebook, settings) as env:
            result = subprocess.run(
                [sys.executable, str(notebook)],
                cwd=settings.root,
                env={**os.environ, **env},
            )
            if result.returncode != 0:
                raise ComputeError(
                    f"{relative} failed (exit code {result.returncode}); "
                    "fix it and run doc-compute again."
                )


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(
        prog="doc-compute",
        description="Run the notebooks that publish results to the document.",
    )
    parser.add_argument("names", nargs="*", help="notebook names (default: all)")
    parser.add_argument(
        "--outdated", action="store_true", help="run only outdated notebooks"
    )
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        notebooks = select_notebooks(settings, args.names, args.outdated)
    except (ValueError, OSError) as error:
        print(f"doc-compute: {error}", file=sys.stderr)
        return 2
    if not notebooks:
        print("Nothing to compute: all notebooks are up to date.")
        return 0
    try:
        run_notebooks(settings, notebooks)
    except (ComputeError, ValueError, OSError) as error:
        print(f"doc-compute: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
