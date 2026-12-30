"""Shared CV lines, tested on synthetic workspaces only."""
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("shared_lines", ROOT / "scripts" / "shared_lines.py")
shared = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shared)

LINES = {"work.setup": r"Cut setup time by 40\%.", "work.title": "New Title (Python)"}


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "ws"
    shutil.copytree(ROOT / "sample", root)
    (root / "shared_lines.yaml").write_text("lines:\n  work.setup: >-\n    Cut setup time by\n    40\\%.\n")
    old = "\\item Old wording. % ev:uptime_result % shared:work.setup\n"
    (root / "cv_bases" / "example.tex").write_text(old)
    (root / "master_cv" / "master.tex").write_text("Untouched text.\n" + old)
    monkeypatch.setattr(shared, "render", fake_render)
    monkeypatch.setattr(shared, "page_count", lambda path: 2)
    return root


def fake_render(src, out):
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("pdf of " + src.read_text())


def run(root, *args):
    return shared.main(["--config", str(root / "cv-job.yaml"), *args])


@pytest.mark.parametrize(("line", "expected"), [
    (r"    \item Old 5\% text. % ev:work % shared:work.setup",
     r"    \item Cut setup time by 40\%. % ev:work % shared:work.setup"),
    (r"Old sentence. % shared:work.setup", r"Cut setup time by 40\%. % shared:work.setup"),
    (r"    \item \textbf{Old:} % shared:work.title", r"    \item \textbf{New Title (Python):} % shared:work.title"),
    (r"\projectheading{Old} % shared:work.title", r"\projectheading{New Title (Python)} % shared:work.title"),
    (r"\item Not shared. % ev:work", r"\item Not shared. % ev:work"),
])
def test_fill_replaces_only_marked_text(line, expected):
    assert shared.fill(line, LINES, "cv.tex")[0] == expected


def test_fill_rejects_unknown_ids_and_markers_without_text():
    with pytest.raises(ValueError, match="cv.tex:2: unknown shared line nope"):
        shared.fill("x\n\\item Text. % shared:nope", LINES, "cv.tex")
    with pytest.raises(ValueError, match="no text"):
        shared.fill("% shared:work.setup", LINES, "cv.tex")


@pytest.mark.parametrize("line", [
    r"\item Text. % shared:work.setup % ev:work",
    r"\item Text. % shared:Work.Setup",
    r"\item Text. % shared: work.setup",
])
def test_fill_rejects_markers_it_would_otherwise_skip(line):
    with pytest.raises(ValueError, match="cv.tex:1: a shared marker must be"):
        shared.fill(line, LINES, "cv.tex")


def test_check_reports_and_writes_nothing(workspace, capsys):
    before = (workspace / "cv_bases" / "example.tex").read_text()
    assert run(workspace) == 1
    assert "Old wording." in capsys.readouterr().out
    assert (workspace / "cv_bases" / "example.tex").read_text() == before


def test_write_updates_every_cv_and_pdf_but_not_applications(workspace):
    sent = workspace / "applications" / "job" / "cv.tex"
    sent.parent.mkdir()
    sent.write_text("\\item Sent wording. % shared:work.setup\n")
    assert run(workspace, "--write") == 0
    for name in ("cv_bases/example", "master_cv/master"):
        assert r"\item Cut setup time by 40\%." in (workspace / f"{name}.tex").read_text()
        assert r"40\%" in (workspace / f"{name}.pdf").read_text()
    assert "Untouched text." in (workspace / "master_cv" / "master.tex").read_text()
    assert "Sent wording." in sent.read_text()
    assert run(workspace) == 0


def test_a_base_over_two_pages_changes_nothing(workspace, monkeypatch, capsys):
    monkeypatch.setattr(shared, "page_count", lambda path: 3)
    before = {p: p.read_bytes() for p in workspace.rglob("*") if p.is_file()}
    assert run(workspace, "--write") == 2
    assert "nothing was changed" in capsys.readouterr().err
    assert {p: p.read_bytes() for p in workspace.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("content", ["lines: {}", "lines:\n  a: ''", "lines:\n  a: 40% less", "[]"])
def test_bad_shared_files_are_refused(workspace, content):
    (workspace / "shared_lines.yaml").write_text(content)
    assert run(workspace) == 2


def test_missing_shared_file_is_an_error(workspace):
    (workspace / "shared_lines.yaml").unlink()
    assert run(workspace) == 2
