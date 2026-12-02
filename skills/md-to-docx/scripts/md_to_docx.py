"""Markdown -> DOCX converter with BNTU formatting.

Converts .md to .docx per Дипломное проектирование. Методические указания
(БНТУ, 2024), section 4.

Formatting defaults (hardcoded):
  - Times New Roman 14 pt, line spacing exactly 18 pt, justified (по ширине)
  - Margins: left 30 mm, right 15 mm, top/bottom 20 mm
  - Paragraph indent 1.25 cm (first line)
  - H1: 16 pt Bold, ALL CAPS, page break before, 1.25 cm indent
  - H2: 14 pt Bold, sentence case, 1.25 cm indent
  - H3: 14 pt Bold
  - Numbered lists: real Word numbering «1)», bulleted lists: real Word
    bullets «–» (marker on the 1.25 cm indent, nesting step 1.25 cm)
  - Tables: 0.5 pt borders, 12 pt compact
  - Code: Consolas 11 pt
  - Figure captions: centred (detected by «Рисунок X.Y» prefix)
  - Table captions: left-aligned before table (detected by «Таблица X.Y» prefix)

Hard-wrapped Markdown lines are merged into one justified paragraph; a
trailing double space (or backslash) keeps a soft line break.

Usage:
    python md_to_docx.py <input.md> <output.docx>
"""

import re
import sys
from pathlib import Path
from urllib.parse import unquote

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.image import Image as DocxImage
from docx.shared import Cm, Mm, Pt, RGBColor
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

# ---------------------------------------------------------------------------
# Regular expressions
# ---------------------------------------------------------------------------
INLINE_RE = re.compile(
    r"(\*\*.+?\*\*|\*[^*\n]+?\*|`[^`]+`|\[[^\]]+\]\([^)]+\))"
)
LINK_RE = re.compile(r"^\[([^\]]+)\]\(([^)]+)\)$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")
BULLET_RE = re.compile("^[-*+\u2013\u2014]\\s+")
NUMBERED_RE = re.compile(r"^(\d+)[.)]\s+")
FENCE_RE = re.compile(r"^(```+|~~~+)")
TBL_CAP_RE = re.compile(r"^Таблица\s+\d+(?:\.\d+)?\s")
FIG_CAP_RE = re.compile(r"^Рисунок\s+\d+(?:\.\d+)?\s")
IMAGE_RE = re.compile(
    r"^!\[(?P<alt>[^\]]*)\]\(\s*(?P<path>.+?)(?:\s+\"[^\"]*\")?\s*\)\s*$"
)

# Formats python-docx can read without extra dependencies (no Pillow needed).
SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff"}

# 1.25 cm of first-line indent in twips (1 cm = 567 twips). List markers are
# placed exactly on this indent, so lists line up with the body text.
INDENT_TWIPS = 709

# BNTU: body text is justified (по ширине).
BODY_ALIGNMENT = WD_ALIGN_PARAGRAPH.JUSTIFY

# Text block width: 210 mm page - 30 mm left margin - 15 mm right margin.
MAX_IMAGE_WIDTH = Cm(16.5)
# Height limit leaves room for the caption and both page margins (297 - 40 mm).
MAX_IMAGE_HEIGHT = Cm(19.0)

# Figure captions: italic 12 pt, centred, no indent (BNTU).
CAPTION_SIZE = 12

# ---------------------------------------------------------------------------
# Inline run helpers
# ---------------------------------------------------------------------------


def _set_run_font(run, name="Times New Roman", size=14, bold=False,
                  italic=False, color=None):
    """Apply consistent font to a run."""
    run.font.name = name
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = color


def _add_code_run(paragraph, text, bold=False, italic=False):
    """Monospaced code run: Consolas 11 pt, dark grey."""
    run = paragraph.add_run(text)
    run.font.name = "Consolas"
    run.font.size = Pt(11)
    run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
    run.bold = bold
    run.italic = italic


def _add_text_run(paragraph, text, bold=False, italic=False):
    """Add plain text; a newline inside becomes a soft line break."""
    for idx, piece in enumerate(text.split("\n")):
        if idx:
            paragraph.add_run().add_break()
        if piece:
            run = paragraph.add_run(piece)
            _set_run_font(run, bold=bold, italic=italic)


def add_runs(paragraph, text, bold=False, italic=False):
    """Parse inline **bold**, *italic*, `code`, [link](url)."""
    for part in INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            add_runs(paragraph, part[2:-2], bold=True, italic=italic)
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            add_runs(paragraph, part[1:-1], bold=bold, italic=True)
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            _add_code_run(paragraph, part[1:-1], bold=bold, italic=italic)
        else:
            m = LINK_RE.match(part)
            if m:
                label, url = m.group(1), m.group(2)
                run = paragraph.add_run(label)
                _set_run_font(run, bold=bold, italic=italic)
                p2 = paragraph.add_run(" (")
                _set_run_font(p2, bold=bold, italic=italic)
                ur = paragraph.add_run(url)
                _set_run_font(ur, bold=bold, italic=italic,
                              color=RGBColor(0x55, 0x55, 0x55))
                ur.underline = True
                p3 = paragraph.add_run(")")
                _set_run_font(p3, bold=bold, italic=italic)
            else:
                _add_text_run(paragraph, part, bold=bold, italic=italic)
# ---------------------------------------------------------------------------
# Table helpers
# ---------------------------------------------------------------------------


def split_row(line):
    """Split pipe-table row, handle escaped pipes."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    cells = re.split(r"(?<!\\)\|", text)
    return [cell.replace("\\|", "|").strip() for cell in cells]


def is_separator(row):
    """Check |---|---| row."""
    cells = [c for c in split_row(row) if c != ""]
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", c) for c in cells)


def _set_cell_borders(cell):
    """0.5 pt (sz=4) solid black borders on all sides."""
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:color"), "000000")
        el.set(qn("w:space"), "0")
        borders.append(el)
    tcPr.append(borders)


def flush_table(doc, rows, caption=None):
    """Build BNTU-formatted table with optional caption above."""
    if not rows:
        return
    header = split_row(rows[0])
    if not header:
        return
    body = [split_row(r) for r in rows[1:] if not is_separator(r)]

    if caption:
        cp = doc.add_paragraph()
        cp.alignment = WD_ALIGN_PARAGRAPH.LEFT
        cp.paragraph_format.first_line_indent = Cm(1.25)
        cp.paragraph_format.space_after = Pt(0)
        cp.paragraph_format.space_before = Pt(18)
        cp.paragraph_format.line_spacing = Pt(18)
        add_runs(cp, caption)

    table = doc.add_table(rows=1, cols=len(header))
    table.style = "Table Grid"
    for row_obj in table.rows:
        for cell in row_obj.cells:
            _set_cell_borders(cell)

    for i, ct in enumerate(header):
        cell = table.rows[0].cells[i]
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = Pt(14)
        add_runs(p, ct)
        for r in p.runs:
            _set_run_font(r, size=12, bold=True)

    for row_cells in body:
        cells = table.add_row().cells
        for i, ct in enumerate(row_cells[:len(header)]):
            p = cells[i].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.first_line_indent = Cm(0)
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = Pt(14)
            add_runs(p, ct)
            for r in p.runs:
                _set_run_font(r, size=12)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(0)
    sp.paragraph_format.first_line_indent = Cm(0)
    sp.paragraph_format.line_spacing = Pt(18)
# ---------------------------------------------------------------------------
# List helpers -- real Word lists (w:numbering), BNTU punctuation
# ---------------------------------------------------------------------------


def join_lines(raw_lines):
    """Join hard-wrapped Markdown lines into a single paragraph.

    A trailing double space (or backslash) is a Markdown hard break and is
    kept as a soft line break inside the paragraph.
    """
    parts = []
    pending_break = False
    for raw in raw_lines:
        hard_break = raw.endswith("  ") or raw.rstrip().endswith("\\")
        text = raw.strip()
        if text.endswith("\\"):
            text = text[:-1].rstrip()
        if parts:
            parts.append("\n" if pending_break else " ")
        parts.append(text)
        pending_break = hard_break
    return "".join(parts)


def _push_list_item(block, indent, kind, text, number=None, on_restart=None):
    """Add one item to the current list block, detecting its nesting level."""
    if block is None:
        block = {"items": [], "indents": []}
    stack = block["indents"]
    while stack and indent < stack[-1]:
        stack.pop()
    if not stack or indent > stack[-1]:
        stack.append(indent)
    level = min(len(stack) - 1, 3)

    # A fresh «1)» starts a new list only after a list that already progressed
    # («1. 1. 1.» from LLM output must stay one list).
    previous = None
    if level == 0:
        for item in reversed(block["items"]):
            if item["level"] == 0 and item["kind"] == kind:
                previous = item
                break
    restarts = (
        number == 1
        and previous is not None
        and (previous["number"] or 0) >= 2
    )
    if restarts:
        if on_restart is not None:
            on_restart()
        block = {"items": [], "indents": [indent]}

    block["items"].append({
        "level": level,
        "kind": kind,
        "lines": [text],
        "number": number,
    })
    return block


def _list_punctuation(text, last):
    """BNTU list ending: ';' for every item, '.' for the last one."""
    if text.endswith(":"):
        return text, ""
    text = re.sub(r"\s*[;.]\s*$", "", text)
    return text, ("." if last else ";")


# Child elements of w:pPr that must follow w:numPr (schema order matters).
_NUM_PR_SUCCESSORS = (
    "w:suppressLineNumbers", "w:pBdr", "w:shd", "w:tabs", "w:suppressAutoHyphens",
    "w:kinsoku", "w:wordWrap", "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE",
    "w:autoSpaceDN", "w:bidi", "w:adjustRightInd", "w:snapToGrid", "w:spacing",
    "w:ind", "w:contextualSpacing", "w:mirrorIndents", "w:suppressOverlap", "w:jc",
    "w:textDirection", "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl",
    "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange",
)


class BntuNumbering:
    """Creates real Word list definitions (w:numbering) for BNTU lists.

    Bulleted items get the en-dash marker «–», numbered items the BNTU
    «1)» format.  One w:num instance is created per (level, kind) group of
    a list block, so every list block restarts its numbering from 1.
    """

    BULLET = "bullet"
    NUMBERED = "numbered"
    KINDS = (BULLET, NUMBERED)
    LEVELS = 4

    def __init__(self, doc):
        self._root = doc.part.numbering_part.element
        self._next_abstract = (
            self._max_id("w:abstractNum", "w:abstractNumId") + 1
        )
        self._next_num = self._max_id("w:num", "w:numId") + 1
        self._abstract = {
            kind: self._add_abstract_num(kind) for kind in self.KINDS
        }

    def new_block(self, starts):
        """Map {(level, kind): first number} to {key: num_id} for one block."""
        return {
            key: self._add_num(key[1], key[0], start)
            for key, start in starts.items()
        }

    def _max_id(self, tag, attr):
        """Largest existing id of the given element kind (0 when absent)."""
        ids = [int(el.get(qn(attr))) for el in self._root.findall(qn(tag))]
        return max(ids) if ids else 0

    def _add_abstract_num(self, kind):
        """Abstract definition with 4 levels of one kind; returns its id."""
        abstract_id = self._next_abstract
        self._next_abstract += 1
        abstract = OxmlElement("w:abstractNum")
        abstract.set(qn("w:abstractNumId"), str(abstract_id))
        multi = OxmlElement("w:multiLevelType")
        multi.set(qn("w:val"), "multilevel")
        abstract.append(multi)
        for level in range(self.LEVELS):
            abstract.append(_numbering_level(level, kind))
        # Schema order: every w:abstractNum precedes the first w:num.
        first_num = self._root.find(qn("w:num"))
        if first_num is None:
            self._root.append(abstract)
        else:
            first_num.addprevious(abstract)
        return abstract_id

    def _add_num(self, kind, level, start):
        """Concrete list instance: abstract definition + start override."""
        num_id = self._next_num
        self._next_num += 1
        num = OxmlElement("w:num")
        num.set(qn("w:numId"), str(num_id))
        ref = OxmlElement("w:abstractNumId")
        ref.set(qn("w:val"), str(self._abstract[kind]))
        num.append(ref)
        override = OxmlElement("w:lvlOverride")
        override.set(qn("w:ilvl"), str(level))
        start_el = OxmlElement("w:startOverride")
        start_el.set(qn("w:val"), str(start))
        override.append(start_el)
        num.append(override)
        self._root.append(num)
        return num_id


def _numbering_level(level, kind):
    """Build one <w:lvl>: marker on the 1.25 cm indent, text right after it."""
    el = OxmlElement("w:lvl")
    el.set(qn("w:ilvl"), str(level))
    start = OxmlElement("w:start")
    start.set(qn("w:val"), "1")
    el.append(start)
    fmt = OxmlElement("w:numFmt")
    fmt.set(qn("w:val"), "bullet" if kind == "bullet" else "decimal")
    el.append(fmt)
    suff = OxmlElement("w:suff")
    suff.set(qn("w:val"), "space")
    el.append(suff)
    text = OxmlElement("w:lvlText")
    # "%1)" is a Word placeholder for the counter of the first level: the
    # marker must stay dynamic, otherwise every item shows the same "1)".
    marker = "\u2013" if kind == "bullet" else "%{0})".format(level + 1)
    text.set(qn("w:val"), marker)
    el.append(text)
    jc = OxmlElement("w:lvlJc")
    jc.set(qn("w:val"), "left")
    el.append(jc)
    ppr = OxmlElement("w:pPr")
    ind = OxmlElement("w:ind")
    ind.set(qn("w:left"), str(INDENT_TWIPS * level))
    ind.set(qn("w:firstLine"), str(INDENT_TWIPS))
    ppr.append(ind)
    el.append(ppr)
    rpr = OxmlElement("w:rPr")
    fonts = OxmlElement("w:rFonts")
    for attr in ("w:ascii", "w:hAnsi", "w:cs"):
        fonts.set(qn(attr), "Times New Roman")
    rpr.append(fonts)
    for tag in ("w:sz", "w:szCs"):
        size = OxmlElement(tag)
        size.set(qn("w:val"), "28")
        rpr.append(size)
    el.append(rpr)
    return el


def apply_numbering(paragraph, level, num_id):
    """Attach w:numPr so Word treats the paragraph as a real list item."""
    ppr = paragraph._p.get_or_add_pPr()
    numpr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), str(level))
    numpr.append(ilvl)
    num_id_el = OxmlElement("w:numId")
    num_id_el.set(qn("w:val"), str(num_id))
    numpr.append(num_id_el)
    ppr.insert_element_before(numpr, *_NUM_PR_SUCCESSORS)


def _emit_list(doc, numbering, items):
    """Render collected items as real Word list paragraphs."""
    if not items:
        return
    items = [it for it in items if any(ln.strip() for ln in it["lines"])]
    if not items:
        return
    starts = {}
    for item in items:
        key = (item["level"], item["kind"])
        starts.setdefault(key, item["number"] or 1)
    num_ids = numbering.new_block(starts)
    last = len(items) - 1
    for idx, item in enumerate(items):
        text, ending = _list_punctuation(join_lines(item["lines"]).strip(),
                                         idx == last)
        para = doc.add_paragraph()
        para.alignment = BODY_ALIGNMENT
        para.paragraph_format.space_before = Pt(0)
        para.paragraph_format.space_after = Pt(0)
        para.paragraph_format.line_spacing = Pt(18)
        apply_numbering(para, item["level"],
                        num_ids[(item["level"], item["kind"])])
        add_runs(para, text)
        if ending:
            run = para.add_run(ending)
            _set_run_font(run)


# ---------------------------------------------------------------------------
# Code block helper
# ---------------------------------------------------------------------------


def add_code_line(doc, text):
    """Add a single line inside a fenced code block."""
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.LEFT
    para.paragraph_format.left_indent = Cm(1.25)
    para.paragraph_format.first_line_indent = Cm(0)
    para.paragraph_format.space_before = Pt(0)
    para.paragraph_format.space_after = Pt(0)
    para.paragraph_format.line_spacing = 1.0
    _add_code_run(para, text)


# ---------------------------------------------------------------------------
# Figure helpers -- inline pictures with BNTU captions
# ---------------------------------------------------------------------------


def resolve_image_path(raw_path, base_dir):
    """Find the image file behind a Markdown path.

    Accepts absolute paths, ``file://`` URLs, percent-encoded names and paths
    relative to the source .md directory (then to the working directory).
    Returns ``None`` when nothing exists, so the caller can warn and insert a
    one-line placeholder instead.
    """
    text = unquote(raw_path.strip().strip("<>").strip())
    for prefix in ("file:///", "file://"):
        if text.lower().startswith(prefix):
            text = text[len(prefix):]
            break
    if not text:
        return None
    path = Path(text)
    candidates = [path] if path.is_absolute() else [
        Path(base_dir) / path,
        Path.cwd() / path,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def image_block_size(path, max_width=MAX_IMAGE_WIDTH, max_height=MAX_IMAGE_HEIGHT):
    """Picture size on the page: fits the text block, keeps the aspect ratio.

    Small images are inserted at their natural size -- upscaling would only
    blur screenshots.
    """
    image = DocxImage.from_file(str(path))
    width, height = image.scaled_dimensions(max_width, None)
    if height > max_height:
        width, height = image.scaled_dimensions(None, max_height)
    if width > image.width:
        width, height = image.width, image.height
    return width, height


def add_figure_caption(doc, text, space_before=Pt(18)):
    """Caption under a figure: centred, italic, 12 pt, no indent (BNTU)."""
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fmt = para.paragraph_format
    fmt.first_line_indent = Cm(0)
    fmt.space_before = space_before
    fmt.space_after = Pt(18)
    fmt.line_spacing = Pt(18)
    add_runs(para, text)
    # Caption typography is set run by run: add_runs() writes body-size runs.
    for run in para.runs:
        run.font.size = Pt(CAPTION_SIZE)
        run.italic = True


def add_figure(doc, image_path, caption=None, *, alt=None, missing_name="",
               keep_with_next=False):
    """Centred picture (or a one-line placeholder) with an optional caption.

    ``image_path is None`` means the file is missing or unreadable: a single
    grey italic line «Здесь должно быть изображение: <имя>» is written instead
    of the picture, so the author sees what to insert and where.
    """
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fmt = para.paragraph_format
    fmt.first_line_indent = Cm(0)
    fmt.space_before = Pt(18)
    fmt.space_after = Pt(6) if caption else Pt(18)
    fmt.keep_with_next = bool(caption) or keep_with_next

    if image_path is None:
        # Text placeholder: exact 18 pt keeps it on the body baseline grid.
        fmt.line_spacing = Pt(18)
        run = para.add_run(
            "Здесь должно быть изображение: {0}".format(missing_name)
        )
        run.font.name = "Times New Roman"
        run.font.size = Pt(14)
        run.italic = True
        run.font.color.rgb = RGBColor(0x70, 0x70, 0x70)
    else:
        # Single spacing: an exact ("Точно") line height crops the picture to
        # the height of one text line.
        fmt.line_spacing = 1.0
        width, height = image_block_size(image_path)
        run = para.add_run()
        run.add_picture(str(image_path), width=width, height=height)
        inlines = run._r.xpath(".//wp:inline")
        if alt and inlines:
            inlines[0].docPr.set("descr", alt)

    if caption:
        add_figure_caption(doc, caption, space_before=Pt(6))
# ---------------------------------------------------------------------------
# Document style setup (BNTU defaults)
# ---------------------------------------------------------------------------

# Theme-font attributes of w:rFonts.  In OOXML they take precedence over the
# explicit w:ascii / w:hAnsi, so a style that carries them is rendered with the
# font from word/theme/theme1.xml (Calibri) even after style.font.name is set.
THEME_FONT_ATTRS = ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme")
FONT_SLOTS = ("ascii", "hAnsi", "eastAsia", "cs")


def pin_style_fonts(doc, name="Times New Roman"):
    """Pin explicit fonts in every style by dropping theme-font references.

    The python-docx template defines Heading 1-6 (and a few other styles) via
    w:asciiTheme="majorHAnsi"; Word renders such styles with the theme font and
    ignores the "Times New Roman" written by style.font.name, dropping the
    redundant explicit font once the file is saved.  Every w:rFonts of the
    styles part is cleaned here: theme attributes are removed and missing slots
    are filled with the font already set on the element (or with *name*).
    """
    for rfonts in doc.styles.element.iter(qn("w:rFonts")):
        explicit = rfonts.get(qn("w:ascii")) or name
        for attr in THEME_FONT_ATTRS:
            rfonts.attrib.pop(qn("w:" + attr), None)
        for slot in FONT_SLOTS:
            if not rfonts.get(qn("w:" + slot)):
                rfonts.set(qn("w:" + slot), explicit)


def setup_bntu_document(doc):
    """Apply all BNTU page and style defaults to a fresh Document."""
    for sec in doc.sections:
        sec.top_margin = Mm(20)
        sec.bottom_margin = Mm(20)
        sec.left_margin = Mm(30)
        sec.right_margin = Mm(15)

    # Normal (body text)
    n = doc.styles["Normal"]
    n.font.name = "Times New Roman"
    n.font.size = Pt(14)
    n.font.bold = False
    n.font.color.rgb = RGBColor(0, 0, 0)
    npf = n.paragraph_format
    npf.line_spacing = Pt(18)
    npf.first_line_indent = Cm(1.25)
    npf.space_before = Pt(0)
    npf.space_after = Pt(0)
    npf.widow_control = True
    npf.alignment = BODY_ALIGNMENT

    # Heading 1 (section) — 16 pt Bold, ALL CAPS (done at call site), page break
    h1 = doc.styles["Heading 1"]
    h1.font.name = "Times New Roman"
    h1.font.size = Pt(16)
    h1.font.bold = True
    h1.font.color.rgb = RGBColor(0, 0, 0)
    h1pf = h1.paragraph_format
    h1pf.line_spacing = Pt(18)
    h1pf.first_line_indent = Cm(1.25)
    h1pf.space_before = Pt(18)
    h1pf.space_after = Pt(18)
    h1pf.page_break_before = True
    h1pf.keep_with_next = True
    h1pf.widow_control = True
    h1pf.alignment = WD_ALIGN_PARAGRAPH.LEFT

    # Heading 2 (subsection) — 14 pt Bold
    h2 = doc.styles["Heading 2"]
    h2.font.name = "Times New Roman"
    h2.font.size = Pt(14)
    h2.font.bold = True
    h2.font.color.rgb = RGBColor(0, 0, 0)
    h2pf = h2.paragraph_format
    h2pf.line_spacing = Pt(18)
    h2pf.first_line_indent = Cm(1.25)
    h2pf.space_before = Pt(18)
    h2pf.space_after = Pt(18)
    h2pf.keep_with_next = True
    h2pf.widow_control = True
    h2pf.alignment = WD_ALIGN_PARAGRAPH.LEFT

    # Heading 3 — 14 pt Bold
    h3 = doc.styles["Heading 3"]
    h3.font.name = "Times New Roman"
    h3.font.size = Pt(14)
    h3.font.bold = True
    h3.font.color.rgb = RGBColor(0, 0, 0)
    h3pf = h3.paragraph_format
    h3pf.line_spacing = Pt(18)
    h3pf.first_line_indent = Cm(1.25)
    h3pf.space_before = Pt(18)
    h3pf.space_after = Pt(12)
    h3pf.keep_with_next = True
    h3pf.widow_control = True
    h3pf.alignment = WD_ALIGN_PARAGRAPH.LEFT

    # Heading 4–6 — 13 pt Bold
    for lv in (4, 5, 6):
        hx = doc.styles[f"Heading {lv}"]
        hx.font.name = "Times New Roman"
        hx.font.size = Pt(13)
        hx.font.bold = True
        hx.font.color.rgb = RGBColor(0, 0, 0)
        hxpf = hx.paragraph_format
        hxpf.line_spacing = Pt(18)
        hxpf.first_line_indent = Cm(1.25)
        hxpf.space_before = Pt(12)
        hxpf.space_after = Pt(6)
        hxpf.widow_control = True
        hxpf.alignment = WD_ALIGN_PARAGRAPH.LEFT

    # Intense Quote (blockquote) — same as body
    iq = doc.styles["Intense Quote"]
    iq.font.name = "Times New Roman"
    iq.font.size = Pt(14)
    iq.font.color.rgb = RGBColor(0, 0, 0)
    iqpf = iq.paragraph_format
    iqpf.line_spacing = Pt(18)
    iqpf.first_line_indent = Cm(1.25)
    iqpf.alignment = BODY_ALIGNMENT

    # Theme fonts would override every font set above (Word then renders
    # headings in Calibri), so they are replaced with explicit names.
    pin_style_fonts(doc)


# ---------------------------------------------------------------------------
# Main conversion
# ---------------------------------------------------------------------------


def add_body_paragraph(doc, text):
    """Add a justified body paragraph (по ширине, отступ 1.25 см)."""
    para = doc.add_paragraph()
    para.alignment = BODY_ALIGNMENT
    add_runs(para, text)
    return para


def convert(src_path, dst_path):
    """Convert a Markdown file to a BNTU-formatted .docx.

    Returns a dict with ``images`` (pictures inserted) and ``missing``
    (paths that could not be resolved -- a placeholder line was written
    instead).
    """
    with open(src_path, "r", encoding="utf-8-sig") as fh:
        lines = fh.read().splitlines()

    doc = Document()
    setup_bntu_document(doc)
    numbering = BntuNumbering(doc)

    table_rows = []
    saved_caption = None
    in_code = False
    in_comment = False

    base_dir = Path(src_path).resolve().parent
    stats = {"images": 0, "missing": []}

    para_lines = []       # hard-wrapped lines of the current paragraph
    quote_lines = []      # hard-wrapped lines of the current blockquote
    list_block = None     # current list block, see _push_list_item()
    blank_since_item = False

    def flush_paragraph():
        nonlocal para_lines
        if para_lines:
            add_body_paragraph(doc, join_lines(para_lines))
            para_lines = []

    def flush_quote():
        nonlocal quote_lines
        if quote_lines:
            para = doc.add_paragraph(style="Intense Quote")
            para.alignment = BODY_ALIGNMENT
            add_runs(para, join_lines(quote_lines))
            quote_lines = []

    def flush_list():
        nonlocal list_block
        if list_block is not None:
            _emit_list(doc, numbering, list_block["items"])
            list_block = None

    def flush_table_rows():
        nonlocal table_rows, saved_caption
        if table_rows:
            flush_table(doc, table_rows, saved_caption)
            table_rows = []
            saved_caption = None

    def flush_all():
        flush_paragraph()
        flush_quote()
        flush_list()

    for idx, raw in enumerate(lines):
        stripped = raw.strip()

        # --- Inside an HTML comment <!-- ... --> ---
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            continue

        # --- Inside a fenced code block ---
        if in_code:
            if FENCE_RE.match(stripped):
                in_code = False
            else:
                add_code_line(doc, raw.rstrip())
            continue

        # --- HTML comment starts (<!-- TOC --> is a build marker, not text) ---
        if stripped.startswith("<!--"):
            flush_all()
            in_comment = "-->" not in stripped
            continue

        # --- Fenced code block starts ---
        if FENCE_RE.match(stripped):
            flush_all()
            flush_table_rows()
            in_code = True
            continue

        # --- Pipe table row ---
        if stripped.startswith("|"):
            flush_all()
            table_rows.append(raw.rstrip())
            continue

        # A non-table line closes the current table
        flush_table_rows()

        # --- Blank line: closes the paragraph, a list may continue ---
        if not stripped:
            flush_paragraph()
            flush_quote()
            blank_since_item = True
            continue

        # --- Horizontal rule ---
        if stripped in ("---", "***", "___"):
            flush_all()
            continue

        indent = len(raw) - len(raw.lstrip(" "))

        # --- Heading ---
        h = HEADING_RE.match(stripped)
        if h:
            flush_all()
            hl = len(h.group(1))
            text = h.group(2).strip()
            if hl == 1:
                text = text.upper()  # BNTU: section headings ALL CAPS
            doc.add_heading(text, level=hl)
            heading = doc.paragraphs[-1]
            heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
            # Belt and braces: explicit run fonts, so a heading keeps TNR even
            # if Word re-applies the theme font to the style later.
            for run in heading.runs:
                run.font.name = "Times New Roman"
                if hl >= 4:
                    run.font.size = Pt(13)
                elif hl == 1:
                    run.font.size = Pt(16)
                else:
                    run.font.size = Pt(14)
                run.font.color.rgb = RGBColor(0, 0, 0)
            continue

        # --- Blockquote ---
        if stripped.startswith(">"):
            flush_paragraph()
            flush_list()
            quote_lines.append(stripped.lstrip(">").strip())
            continue

        # --- Image: ![alt](path) ---
        image = IMAGE_RE.match(stripped)
        if image:
            flush_all()
            alt = image.group("alt").strip()
            raw_path = image.group("path").strip()
            target = resolve_image_path(raw_path, base_dir)
            if target is not None and target.suffix.lower() not in SUPPORTED_IMAGE_EXTS:
                print("WARNING: unsupported image format: {0}".format(target))
                target = None
            if target is None:
                stats["missing"].append(raw_path)
                print("WARNING: image not found: {0}".format(raw_path))
            else:
                stats["images"] += 1
            next_line = lines[idx + 1].strip() if idx + 1 < len(lines) else ""
            add_figure(
                doc,
                target,
                alt if FIG_CAP_RE.match(alt) else None,
                alt=alt,
                missing_name=Path(raw_path).name or raw_path,
                keep_with_next=bool(FIG_CAP_RE.match(next_line)),
            )
            continue

        # --- Figure caption (centred) ---
        if FIG_CAP_RE.match(stripped):
            flush_all()
            add_figure_caption(doc, stripped)
            continue

        # --- Table caption (saved for next table) ---
        if TBL_CAP_RE.match(stripped):
            flush_all()
            saved_caption = stripped
            continue

        # --- Bullet list (-, *, +, –, —) ---
        bullet = BULLET_RE.match(stripped)
        if bullet:
            flush_paragraph()
            flush_quote()
            text = stripped[bullet.end():]
            list_block = _push_list_item(
                list_block, indent, BntuNumbering.BULLET, text,
                on_restart=flush_list,
            )
            blank_since_item = False
            continue

        # --- Numbered list (1. or 1)) ---
        number = NUMBERED_RE.match(stripped)
        if number:
            flush_paragraph()
            flush_quote()
            list_block = _push_list_item(
                list_block, indent, BntuNumbering.NUMBERED,
                stripped[number.end():], int(number.group(1)),
                on_restart=flush_list,
            )
            blank_since_item = False
            continue

        # --- Wrapped line of the previous list item ---
        if list_block is not None and not blank_since_item and indent > 0:
            list_block["items"][-1]["lines"].append(stripped)
            continue

        # --- Regular paragraph: hard-wrapped lines are merged ---
        flush_quote()
        flush_list()
        para_lines.append(raw)

    # --- End-of-file flush ---
    flush_table_rows()
    flush_all()

    doc.save(dst_path)
    return stats


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("usage: python md_to_docx.py <input.md> <output.docx>")
        raise SystemExit(1)
    convert(sys.argv[1], sys.argv[2])
    print("OK: " + sys.argv[2])