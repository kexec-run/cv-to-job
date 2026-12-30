"""Keep lines that several CVs share in one file, WORKSPACE/shared_lines.yaml.

  uv run scripts/shared_lines.py             # show every CV line that differs from the shared file
  uv run scripts/shared_lines.py --write     # update the master and the bases, and rebuild their PDFs

A TeX line that ends in "% shared:<id>" gets the text stored under that id:

  \\item Built Linux automation. % ev:linux_automation % shared:linux.automation

If the line is only a heading or a bold lead-in, such as \\projectheading{...} or
\\textbf{...:}, the text goes inside the braces and a closing colon is kept.

Only the master CV and the CV bases are read. Job-specific CVs under applications/
keep the wording they were made with. Nothing is written if a PDF fails to build or
a base goes over two pages. After --write, run validate_claims.py: a reworded line
that the experience ledger quotes needs its master_quote updated too.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from render_tex import page_count, render

from cv_job.config import WorkspaceConfig, load_config

FILE_NAME = "shared_lines.yaml"
MAX_BASE_PAGES = 2
SHARED_RE = re.compile(r"(?<!\\)%\s*shared:([a-z][a-z0-9_.]*)\s*$")
ANY_MARKER_RE = re.compile(r"(?<!\\)%.*\bshared\s*:")
LINE_RE = re.compile(r"^(?P<lead>\s*(?:\\item\s+)?)(?P<text>.*?)(?P<tail>\s*(?<!\\)%.*)$")
BRACES_RE = re.compile(r"^(?P<open>\\(?:projectheading|workheading|textbf)\{)[^{}]*?(?P<close>:?\})$")
COMMENT_RE = re.compile(r"(?<!\\)%")


def load_lines(path: Path) -> dict[str, str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    lines = data.get("lines") if isinstance(data, dict) else None
    if not isinstance(lines, dict) or not lines:
        raise ValueError(f"{path} needs a lines mapping")
    result = {}
    for key, value in lines.items():
        text = " ".join(value.split()) if isinstance(value, str) else ""
        if not text:
            raise ValueError(f"{path}: {key} must be non-empty text")
        if COMMENT_RE.search(text):
            raise ValueError(f"{path}: {key} has a bare %; write it as \\%")
        result[key] = text
    return result


def fill(text: str, lines: dict[str, str], name: str) -> tuple[str, list[tuple[str, str, str]], set[str]]:
    """Return the updated TeX, the changes as (id, old, new), and the ids used."""
    out, changes, used = [], [], set()
    for number, line in enumerate(text.split("\n"), 1):
        marker = SHARED_RE.search(line)
        if not marker:
            if ANY_MARKER_RE.search(line):
                raise ValueError(f"{name}:{number}: a shared marker must be '% shared:<id>' at the end of the line")
            out.append(line)
            continue
        key = marker.group(1)
        if key not in lines:
            raise ValueError(f"{name}:{number}: unknown shared line {key}")
        match = LINE_RE.match(line)
        if match is None or not match["text"]:
            raise ValueError(f"{name}:{number}: no text before the shared marker")
        used.add(key)
        braces = BRACES_RE.match(match["text"])
        new = braces["open"] + lines[key] + braces["close"] if braces else lines[key]
        if new != match["text"]:
            changes.append((key, match["text"], new))
        out.append(match["lead"] + new + match["tail"])
    return "\n".join(out), changes, used


def build(updates: dict[Path, str], limited: set[Path]) -> None:
    """Build every PDF first; replace the TeX and PDF files only when all of them are fine."""
    with tempfile.TemporaryDirectory() as tmp:
        built = {}
        for index, (path, text) in enumerate(updates.items()):
            folder = Path(tmp) / str(index)
            folder.mkdir()
            source = folder / path.name
            source.write_text(text, encoding="utf-8")
            pdf = folder / "out" / f"{path.stem}.pdf"
            render(source, pdf)
            pages = page_count(pdf)
            if path in limited and pages > MAX_BASE_PAGES:
                raise ValueError(f"{path.name} would be {pages} pages; nothing was changed")
            built[path] = (source, pdf, pages)
        for path, (source, pdf, pages) in built.items():
            shutil.copyfile(source, path)
            shutil.copyfile(pdf, path.with_suffix(".pdf"))
            print(f"updated {path.name} ({pages} pages)")


def run(config: WorkspaceConfig, write: bool) -> int:
    source = config.workspace / FILE_NAME
    if not source.is_file():
        raise ValueError(f"no shared lines file: {source}")
    lines = load_lines(source)
    bases = sorted(config.path("cv_bases_dir").glob("**/*.tex"))
    masters = sorted(config.path("master_cv_dir").glob("*.tex"))
    updates, used = {}, set()
    for path in [*masters, *bases]:
        text, changes, found = fill(path.read_text(encoding="utf-8"), lines, path.name)
        used |= found
        if changes:
            updates[path] = text
        for key, old, new in changes:
            print(f"{path.name}: {key}\n  - {old}\n  + {new}")
    for key in sorted(lines.keys() - used):
        print(f"unused: {key}")
    if not updates:
        print(f"ok: {len(used)} shared lines match in {len(masters) + len(bases)} CVs")
        return 0
    if not write:
        print("run again with --write to update these CVs")
        return 1
    build(updates, set(bases))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="update the CVs and rebuild their PDFs")
    parser.add_argument("--config", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        return run(load_config(args.config), args.write)
    except (OSError, TypeError, ValueError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
