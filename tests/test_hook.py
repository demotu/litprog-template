"""The pre-render hook in document/_quarto.yml must never stop a render."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import write

REPO = Path(__file__).resolve().parents[1]
HOOK = REPO / "document" / "_freshness.ts"
QUARTO = shutil.which("quarto")
pytestmark = pytest.mark.skipif(QUARTO is None, reason="Quarto is not installed")


def run_hook(
    cwd: Path, path_env: str, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PATH": path_env, **(extra_env or {})}
    return subprocess.run(
        [QUARTO, "run", str(HOOK)],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_hook_is_configured():
    assert "pre-render: _freshness.ts" in (REPO / "document/_quarto.yml").read_text()


def test_hook_without_uv(tmp_path):
    path = os.pathsep.join(
        p
        for p in os.environ["PATH"].split(os.pathsep)
        if p and not shutil.which("uv", path=p)
    )
    result = run_hook(tmp_path, path)
    assert result.returncode == 0, result.stderr
    assert "freshness check skipped" in result.stdout


def test_hook_when_uv_fails(tmp_path):
    write(tmp_path, "pyproject.toml", "[project\n")  # unparsable
    result = run_hook(tmp_path, os.environ["PATH"])
    assert result.returncode == 0, result.stderr
    assert "freshness check skipped" in result.stdout


def test_hook_warns_when_outputs_are_outdated(project):
    pyproject = project / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text(encoding="utf-8").replace(
            'name = "demo"\n', 'name = "demo"\nversion = "0.1.0"\n'
        ),
        encoding="utf-8",
    )
    env = {"UV_PROJECT_ENVIRONMENT": str(REPO / ".venv")}
    result = run_hook(project / "document", os.environ["PATH"], extra_env=env)
    assert result.returncode == 0, result.stderr
    assert "Warning:" in result.stdout
    assert "uv run doc-compute --outdated" in result.stdout


def test_nested_include_matches_quarto(project):
    from my_project.check import expand_includes

    doc = project / "document"
    source = "{{< include parts/_outer.qmd >}}\n"
    write(doc, "index.qmd", source)
    write(doc, "parts/_outer.qmd", "{{< include _inner.qmd >}}\n")
    write(doc, "_inner.qmd", "MainDirectoryMarker\n")
    write(doc, "parts/_inner.qmd", "WrongDirectoryMarker\n")
    result = subprocess.run(
        [QUARTO, "render", "index.qmd", "--to", "html"],
        cwd=doc,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    for text in (
        expand_includes(source, doc),
        (doc / "index.html").read_text(encoding="utf-8"),
    ):
        assert "MainDirectoryMarker" in text
        assert "WrongDirectoryMarker" not in text


def test_render_exact_variables_and_literal_table(project):
    """Exercise Quarto's parsers, including cell boundaries and large integers."""
    import re
    import xml.etree.ElementTree as ET
    from html import unescape
    from zipfile import ZipFile

    import pandas as pd
    from conftest import publish

    from my_project.literate import Table
    from my_project.settings import load_settings

    s = load_settings(project)
    number = 2**53 + 1
    data = pd.DataFrame(
        {
            "<Status>": ["<LOD>", r"A\|B", "A*B*C"],
            "Extra": ["one", "two", "three"],
        }
    )
    publish(
        s.notebooks[0],
        {"big": number, "nested": {"small": -number}},
        settings=s,
        tables={"values": Table(data, "Literal text.")},
    )
    doc = s.document_dir
    write(
        doc,
        "_quarto.yml",
        "project:\n  render: [index.qmd]\n"
        "format:\n  html: default\n  docx: default\n  typst: default\n",
    )
    write(
        doc,
        "index.qmd",
        "{{< var one.big >}} and {{< var one.nested.small >}}\n\n"
        "{{< include generated/one/tables/tbl_values.qmd >}}\n",
    )
    subprocess.run([QUARTO, "render", "."], cwd=doc, check=True, timeout=120)
    html = (doc / "index.html").read_text(encoding="utf-8")
    with ZipFile(doc / "index.docx") as z:
        xml = ET.fromstring(z.read("word/document.xml"))
    rows = [list(data.columns), *data.values.tolist()]
    html_rows = [
        [
            unescape(re.sub("<[^>]+>", "", cell)).strip()
            for cell in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", row, re.S)
        ]
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.S)
    ]
    assert html_rows == rows
    word_rows = [
        ["".join(cell.itertext()).strip() for cell in row.findall("{*}tc")]
        for row in xml.findall(".//{*}tr")
    ]
    assert [r for r in word_rows if len(r) == 2] == rows
    texts = [html, "".join(xml.itertext())]
    if pdftotext := shutil.which("pdftotext"):
        pdf = subprocess.check_output(
            [pdftotext, "-layout", "index.pdf", "-"], cwd=doc, encoding="utf-8"
        )
        texts.append(pdf.replace("−", "-"))
        for row in rows:
            assert " ".join(row) in " ".join(pdf.split())
    for text in texts:
        assert f"{number} and {-number}" in text
