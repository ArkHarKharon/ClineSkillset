"""Finalize a BNTU-styled DOCX: metadata + page numbers in top-right header.

Usage:
    python docx_finalize.py <file.docx> [--title T] [--author A] [--group G]
"""

import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

DEFAULTS = {
    "--title": "",
    "--author": "",
    "--group": "",
}


def add_page_number(paragraph):
    """Insert a PAGE field into the paragraph (no extra text, no dot)."""
    run = paragraph.add_run()
    run.font.name = "Times New Roman"
    run.font.size = Pt(14)

    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")

    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)


def finalize(path, options=None):
    """Set core properties and BNTU page numbering."""
    opts = dict(DEFAULTS)
    opts.update(options or {})

    doc = Document(path)

    # Core properties
    props = doc.core_properties
    props.title = opts["--title"] or ""
    props.author = opts["--author"] or ""
    props.subject = opts["--group"] or ""

    # Page numbers: header, top-right, TNR 14 pt
    section = doc.sections[0]
    section.header.is_linked_to_previous = False
    header = section.header
    hp = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hp.clear()
    add_page_number(hp)

    doc.save(path)


def parse_args(argv):
    path = None
    options = {}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in DEFAULTS:
            if i + 1 >= len(argv):
                raise SystemExit("missing value for " + arg)
            options[arg] = argv[i + 1]
            i += 2
            continue
        if path is None:
            path = arg
            i += 1
            continue
        raise SystemExit("unexpected argument: " + arg)
    if path is None:
        print("usage: python docx_finalize.py <file.docx> "
              "[--title T] [--author A] [--group G]")
        raise SystemExit(1)
    return path, options


if __name__ == "__main__":
    target, opts = parse_args(sys.argv[1:])
    finalize(target, opts)
    print("OK: " + target)