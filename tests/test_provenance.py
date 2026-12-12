from conftest import LOCK_TEXT

from my_project.literate import (
    code_hash,
    content_hash,
    dependencies_hash,
    file_hash,
    provenance,
    stale_reasons,
)
from my_project.settings import load_settings


def test_crlf_and_lf_hash_equal():
    assert content_hash(b"a\r\nb\n") == content_hash(b"a\nb\n")
    assert len(content_hash(b"x")) == 16


def test_code_hash_ignores_checker_and_compute(project):
    pkg = project / "src" / "demo"
    before = code_hash(pkg)
    (pkg / "check.py").write_text("changed = 1\n")
    (pkg / "compute.py").write_text("changed = 1\n")
    assert code_hash(pkg) == before
    (pkg / "analysis.py").write_text("changed = 1\n")
    assert code_hash(pkg) != before


def test_dependencies_hash_ignores_dev_group(project):
    lock = project / "uv.lock"
    before = dependencies_hash(lock, "demo")
    lock.write_text(LOCK_TEXT.replace('version = "3.0"', 'version = "3.1"'))
    assert dependencies_hash(lock, "demo") == before
    lock.write_text(LOCK_TEXT.replace('version = "2.0"', 'version = "2.1"'))
    assert dependencies_hash(lock, "demo") != before


def test_dependencies_hash_follows_extras(project):
    lock = project / "uv.lock"
    text = LOCK_TEXT.replace(
        'dependencies = [{ name = "a" }]',
        'dependencies = [{ name = "a", extra = ["x"] }]',
    ).replace(
        'dependencies = [{ name = "b" }]',
        'dependencies = [{ name = "b" }]\n\n'
        '[package.optional-dependencies]\nx = [{ name = "c" }]',
    )
    lock.write_text(text)
    before = dependencies_hash(lock, "demo")
    lock.write_text(text.replace('version = "3.0"', 'version = "3.1"'))
    assert dependencies_hash(lock, "demo") != before


def test_provenance_paths_are_relative_posix(project):
    s = load_settings(project)
    p = provenance(s.notebooks[0], s, inputs=[project / "data/raw/x.csv"])
    assert p["notebook"] == "notebooks/one.py"
    assert list(p["inputs"]) == ["data/raw/x.csv"]
    assert set(p) == {
        "notebook",
        "notebook_sha256",
        "code_sha256",
        "dependencies_sha256",
        "inputs",
    }


def test_stale_reasons(project):
    s = load_settings(project)
    nb = s.notebooks[0]
    assert stale_reasons(nb, s, {}) == ["missing"]
    variables = {"one": {"provenance": provenance(nb, s)}}
    assert stale_reasons(nb, s, variables) == []
    nb.write_text(nb.read_text() + "# edit\n")
    assert stale_reasons(nb, s, variables) == ["notebook"]


def test_code_hash_orders_files_by_posix_path_case_sensitively(tmp_path):
    """Windows sorts paths case-insensitively; the hash must not depend on it."""
    import hashlib

    for name in ("B.py", "a.py"):
        (tmp_path / name).write_text(f"# {name}\n")
    digest = hashlib.sha256()
    for name in sorted(["B.py", "a.py"]):  # plain string order: "B" before "a"
        digest.update(
            name.encode() + b"\0" + file_hash(tmp_path / name).encode() + b"\0"
        )
    assert code_hash(tmp_path) == digest.hexdigest()[:16]
