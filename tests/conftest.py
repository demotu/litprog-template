"""Shared test helpers: a small throwaway project with two notebooks."""

from pathlib import Path

import pytest

from my_project.literate import export, staged_run

LOCK_TEXT = """\
version = 1
requires-python = ">=3.12"

[[package]]
name = "demo"
version = "0.1.0"
source = { editable = "." }
dependencies = [{ name = "a" }]

[package.dev-dependencies]
dev = [{ name = "c" }]

[[package]]
name = "a"
version = "1.0"
source = { registry = "https://pypi.org/simple" }
dependencies = [{ name = "b" }]

[[package]]
name = "b"
version = "2.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "c"
version = "3.0"
source = { registry = "https://pypi.org/simple" }
"""

PYPROJECT_TEXT = """\
[project]
name = "demo"

[tool.doc-check]
document = "document"
notebooks = ["notebooks/one.py", "notebooks/two.py"]
package = "src/demo"
"""

# A stand-in notebook: a plain script that leaves a marker file when it runs.
NOTEBOOK_TEXT = (
    "from pathlib import Path\n"
    "from my_project.literate import export\n"
    'Path(__file__).with_suffix(".ran").write_text("ok")\n'
    "export(__file__, {})\n"
)


def write(root: Path, rel: str, text: str) -> Path:
    """Write `text` to `root / rel`, creating folders; return the path."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def publish(notebook: Path, variables, *, settings, **kwargs) -> Path:
    """`export` as it works in a doc-compute run, so the outputs are fresh."""
    with staged_run(notebook, settings) as env, pytest.MonkeyPatch.context() as patch:
        for name, value in env.items():
            patch.setenv(name, value)
        return export(notebook, variables, settings=settings, **kwargs)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A minimal project at tmp_path/proj (tmp_path itself stays free)."""
    root = tmp_path / "proj"
    write(root, "pyproject.toml", PYPROJECT_TEXT)
    write(root, "uv.lock", LOCK_TEXT)
    write(
        root,
        "document/_quarto.yml",
        "project:\n  type: default\n  render: [index.qmd]\n"
        "bibliography: references.bib\n",
    )
    write(root, "document/references.bib", "@article{knuth1984,\n  title={LP}\n}\n")
    write(root, "src/demo/__init__.py", "")
    write(root, "src/demo/analysis.py", "value = 1\n")
    write(root, "src/demo/check.py", "checker = 1\n")
    write(root, "src/demo/compute.py", "runner = 1\n")
    write(root, "data/raw/x.csv", "a,b\n1,2\n")
    write(root, "notebooks/one.py", NOTEBOOK_TEXT)
    write(root, "notebooks/two.py", NOTEBOOK_TEXT)
    return root
