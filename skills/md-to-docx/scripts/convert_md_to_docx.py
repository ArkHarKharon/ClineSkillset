"""Convert Markdown to BNTU-formatted DOCX (orchestrator).

Pipeline:
  1. md_to_docx.convert()      — parse .md, build .docx with BNTU styles
  2. docx_finalize.finalize()  — metadata + page numbering (top-right)
  3. Lightweight verification

Usage:
    python convert_md_to_docx.py <input.md> [output.docx] [options]

Options:
    --title T    Document title (topic)
    --author A   Author (student name)
    --group G    Group or grade-book number
    --year Y     Year (default: current)
    --force      Overwrite existing output

Exit codes: 0 = OK, 1 = error.
"""

import argparse
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from docx import Document                     # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml.ns import qn                   # noqa: E402
from docx_finalize import finalize            # noqa: E402
from md_to_docx import convert                # noqa: E402


def detect_title(path, fallback):
    """Pick the first H1 from the markdown as the default title."""
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    return fallback


def source_has_tables(path):
    return any(
        ln.strip().startswith("|")
        for ln in path.read_text(encoding="utf-8-sig").splitlines()
    )


def source_has_lists(path):
    """Rough check: does the source look like it contains Markdown lists?"""
    return any(
        re.match(r"^\s*(?:[-*+\u2013\u2014]\s+|\d+[.)]\s+)", ln)
        for ln in path.read_text(encoding="utf-8-sig").splitlines()
    )


def source_has_images(path):
    """Rough check: does the source reference images ``![alt](path)``?"""
    return any(
        re.match(r"^\s*!\[[^\]]*\]\(.+\)\s*$", ln)
        for ln in path.read_text(encoding="utf-8-sig").splitlines()
    )


def has_numbering(paragraph):
    """True when the paragraph is part of a real Word list (w:numPr)."""
    ppr = paragraph._p.pPr
    return ppr is not None and ppr.find(qn("w:numPr")) is not None


def theme_font_refs(path):
    """Count theme-font references left in styles.xml (0 = fonts pinned)."""
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/styles.xml").decode("utf-8")
    return sum(xml.count(token) for token in ("asciiTheme", "hAnsiTheme"))


def verify(dst, expect_tables, expect_lists=False, expect_images=False,
           stats=None):
    ok = True
    size = dst.stat().st_size
    doc = Document(str(dst))
    paras = list(doc.paragraphs)
    tables = doc.tables
    leftovers = [p.text for p in paras if p.text.strip().startswith("```")]
    list_items = [p for p in paras if has_numbering(p)]
    justified = [
        p for p in paras if p.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    ]

    print(f"output: {dst}")
    print(f"size: {size} bytes")
    print(f"paragraphs: {len(paras)}, tables: {len(tables)}")
    print(f"list items: {len(list_items)}, justified: {len(justified)}")
    print(f"inline images: {len(doc.inline_shapes)}")
    if stats is not None:
        print(f"missing images: {len(stats['missing'])}")
    themed = theme_font_refs(dst)
    print(f"theme font refs: {themed}")

    if size <= 0:
        print("PROBLEM: empty output file")
        ok = False
    if themed:
        print("WARNING: styles still reference theme fonts "
              "(Word may render headings in Calibri)")
    if expect_images and not doc.inline_shapes:
        print("WARNING: source references images but DOCX has none")
    if expect_tables and not tables:
        print("WARNING: source had tables but DOCX has none")
    if expect_lists and not list_items:
        print("WARNING: source had lists but DOCX has no real Word lists")
    if not justified:
        print("WARNING: no justified paragraphs found")
    if leftovers:
        print(f"PROBLEM: {len(leftovers)} literal fence line(s) left")
        ok = False
    return ok


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Convert Markdown to BNTU-formatted DOCX"
    )
    parser.add_argument("input", help="path to source .md file")
    parser.add_argument("output", nargs="?", help="path to target .docx")
    parser.add_argument("--title", default=None)
    parser.add_argument("--author", default="")
    parser.add_argument("--group", default="")
    parser.add_argument("--year", default=str(datetime.now().year))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    src = Path(args.input).expanduser().resolve()
    if not src.is_file():
        print(f"ERROR: input file not found: {src}")
        return 1

    dst = (
        Path(args.output).expanduser().resolve()
        if args.output
        else src.with_suffix(".docx")
    )
    if dst.exists() and not args.force:
        print(f"ERROR: output already exists: {dst}")
        print("Re-run with --force to overwrite.")
        return 1
    dst.parent.mkdir(parents=True, exist_ok=True)

    title = args.title or detect_title(src, src.stem)
    expect_tables = source_has_tables(src)
    expect_lists = source_has_lists(src)
    expect_images = source_has_images(src)

    # 1. Convert
    stats = convert(str(src), str(dst))

    # 2. Finalize (metadata + page numbers)
    finalize(str(dst), {
        "--title": title,
        "--author": args.author,
        "--group": args.group,
    })

    # 3. Verify
    return 0 if verify(dst, expect_tables, expect_lists, expect_images,
                       stats) else 1


if __name__ == "__main__":
    raise SystemExit(main())