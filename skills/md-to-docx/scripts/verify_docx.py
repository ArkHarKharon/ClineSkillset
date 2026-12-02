"""Проверка DOCX: структура, метаданные, колонтитулы, читаемость размеров.

Использование: python verify_docx.py <file.docx>
"""

import os
import sys
import zipfile

from docx import Document


def check(path: str) -> int:
    size = os.path.getsize(path)
    ok = True

    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        print("package parts:", len(names))
        for required in ("[Content_Types].xml", "word/document.xml"):
            if required not in names:
                ok = False
                print("MISSING PART: " + required)
        if "word/header1.xml" in names or "word/header2.xml" in names:
            print("header part: OK")
        else:
            print("header part: not found")
        if any(n.startswith("word/footer") for n in names):
            print("footer part: OK")
        else:
            print("footer part: not found")
        styles_xml = (
            zf.read("word/styles.xml").decode("utf-8")
            if "word/styles.xml" in names else ""
        )
        theme_refs = (
            styles_xml.count("asciiTheme") + styles_xml.count("hAnsiTheme")
        )
        print("theme font refs: {0}".format(theme_refs))
        if theme_refs:
            print("WARNING: styles reference theme fonts "
                  "(headings may render in Calibri)")

    doc = Document(path)
    headings1 = [p.text for p in doc.paragraphs if p.style.name == "Heading 1"]
    headings2 = [p.text for p in doc.paragraphs if p.style.name == "Heading 2"]
    print("file size: {0} bytes".format(size))
    print("paragraphs: {0}, tables: {1}".format(len(doc.paragraphs), len(doc.tables)))
    print("H1: " + " | ".join(headings1))
    print("H2 count: {0}".format(len(headings2)))
    print("table rows: " + ", ".join(str(len(t.rows)) for t in doc.tables))
    print("inline images: {0}".format(len(doc.inline_shapes)))

    props = doc.core_properties
    print("title: {0!r}".format(props.title))
    print("subject: {0!r}".format(props.subject))
    print("author: {0!r}".format(props.author))

    section = doc.sections[0]
    header = section.header.paragraphs[0].text if section.header.paragraphs else ""
    footer = section.footer.paragraphs[0].text if section.footer.paragraphs else ""
    print("header: {0!r}".format(header))
    print("footer: {0!r}".format(footer))

    if not headings1:
        ok = False
        print("PROBLEM: no Heading 1")
    if not doc.tables:
        ok = False
        print("PROBLEM: no tables")
    if "\ufeff" in (headings1[0] if headings1 else ""):
        print("NOTE: BOM detected in first heading")

    print("RESULT: " + ("OK" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python verify_docx.py <file.docx>")
        raise SystemExit(1)
    raise SystemExit(check(sys.argv[1]))