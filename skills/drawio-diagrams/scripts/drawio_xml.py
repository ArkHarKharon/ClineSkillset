"""Проверка, упаковка и распаковка draw.io XML без MCP-сервера.

    python drawio_xml.py check draft.xml
    python drawio_xml.py pack draft.xml out.drawio --name "Схема"
    python drawio_xml.py unpack out.drawio --out draft.xml

`check` ловит типовые дефекты, из-за которых draw.io показывает пустой холст
или обрезанные подписи: битый XML, дубли id, висячие ссылки, самозакрытые
рёбра, литерал \\n в подписи, наложение фигур, текст больше блока.

`pack` оборачивает mxGraphModel в файл .drawio (то, что открывает draw.io
Desktop и понимают list_pages/get_page/set_page MCP-сервера).
`unpack` достаёт первую (или указанную) страницу .drawio в чистый XML.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree as ET

SELF_CLOSING_EDGE_RE = re.compile(r"<mxCell\b[^>]*\bedge=\"1\"[^>]*/>")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
TAG_RE = re.compile(r"<[^>]+>")
BR_RE = re.compile(r"<br\s*/?>", re.I)

CHARS_PER_LINE = 7.0
LINE_HEIGHT = 18.0
PADDING = 16.0
GRID = 10.0


@dataclass
class Issue:
    """Одно замечание проверки."""

    level: str
    code: str
    message: str
    cell: str = ""

    def as_text(self) -> str:
        where = f" [{self.cell}]" if self.cell else ""
        return f"{self.level.upper():7} {self.code:18}{where} {self.message}"

    def as_dict(self) -> dict[str, str]:
        return {"level": self.level, "code": self.code, "cell": self.cell, "message": self.message}


@dataclass
class Report:
    """Результат проверки модели."""

    issues: list[Issue] = field(default_factory=list)
    nodes: int = 0
    edges: int = 0
    labels_missing: int = 0
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    def error(self, code: str, message: str, cell: str = "") -> None:
        self.issues.append(Issue("error", code, message, cell))

    def warn(self, code: str, message: str, cell: str = "") -> None:
        self.issues.append(Issue("warning", code, message, cell))

    def info(self, code: str, message: str, cell: str = "") -> None:
        self.issues.append(Issue("info", code, message, cell))

    @property
    def errors(self) -> list[Issue]:
        return [item for item in self.issues if item.level == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [item for item in self.issues if item.level == "warning"]

    def as_dict(self) -> dict:
        return {
            "nodes": self.nodes,
            "edges": self.edges,
            "labels_missing": self.labels_missing,
            "bbox": {
                "x": self.bbox[0],
                "y": self.bbox[1],
                "width": self.bbox[2],
                "height": self.bbox[3],
            },
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "issues": [item.as_dict() for item in self.issues],
        }


def read_source(arg: str | None) -> tuple[str, str]:
    """Читает XML из файла или stdin ('-'), возвращает текст и подпись источника."""
    if arg in (None, "-"):
        return sys.stdin.read(), "<stdin>"
    path = Path(arg)
    return path.read_text(encoding="utf-8"), str(path)


def write_output(text: str, path: str | None) -> None:
    """Пишет результат в файл или stdout."""
    if path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        print(f"written: {target} ({target.stat().st_size} bytes)")
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")


def decompress_payload(payload: str) -> str:
    """Распаковывает страницу .drawio: base64 + raw deflate + URL-кодирование."""
    raw = base64.b64decode(payload.strip(), validate=False)
    inflated = zlib.decompress(raw, -15)
    return unquote(inflated.decode("utf-8"))


def compress_payload(xml_text: str) -> str:
    """Сжимает страницу .drawio в формат draw.io (для совместимости со старыми файлами)."""
    encoded = xml_text.encode("utf-8")
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    deflated = compressor.compress(encoded) + compressor.flush()
    return base64.b64encode(deflated).decode("ascii")


def resolve_model(xml_text: str) -> ET.Element:
    """Возвращает элемент <mxGraphModel> из сырого XML или из файла .drawio."""
    root = ET.fromstring(xml_text)
    if root.tag == "mxGraphModel":
        return root
    if root.tag != "mxfile":
        raise ValueError(f"неизвестный корень <{root.tag}>: нужен mxGraphModel или mxfile")
    diagrams = root.findall("diagram")
    if not diagrams:
        raise ValueError("в mxfile нет ни одной страницы <diagram>")
    diagram = diagrams[0]
    model = diagram.find("mxGraphModel")
    if model is not None:
        return model
    payload = (diagram.text or "").strip()
    if not payload:
        raise ValueError("страница <diagram> пуста: нет ни mxGraphModel, ни сжатых данных")
    return ET.fromstring(decompress_payload(payload))


def build_mxfile(model: ET.Element, name: str, page_id: str = "page-1") -> str:
    """Оборачивает mxGraphModel в файл .drawio (несжатые страницы — их читает и draw.io, и MCP)."""
    model = _normalized_model(model)
    body = ET.tostring(model, encoding="unicode")
    return (
        '<mxfile host="app.diagrams.net" type="device">\n'
        f'  <diagram id="{page_id}" name="{escape_attr(name)}">\n'
        f"    {body}\n"
        "  </diagram>\n"
        "</mxfile>\n"
    )


def escape_attr(text: str) -> str:
    """Экранирует значение для XML-атрибута (кавычки, амперсанды, угловые скобки)."""
    return (
        text.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _normalized_model(model: ET.Element) -> ET.Element:
    """Гарантирует атрибуты полотна и adaptiveColors, которые ждёт draw.io."""
    model.set("adaptiveColors", model.get("adaptiveColors", "auto"))
    for key, value in (
        ("dx", "800"),
        ("dy", "600"),
        ("grid", "1"),
        ("gridSize", "10"),
        ("guides", "1"),
        ("tooltips", "1"),
        ("connect", "1"),
        ("arrows", "1"),
        ("fold", "1"),
        ("page", "1"),
        ("pageScale", "1"),
        ("pageWidth", "1169"),
        ("pageHeight", "826"),
        ("math", "0"),
        ("shadow", "0"),
    ):
        model.set(key, model.get(key, value))
    return model


def _geometry(cell: ET.Element) -> ET.Element | None:
    return cell.find("mxGeometry")


def _rect(cell: ET.Element) -> tuple[float, float, float, float] | None:
    geometry = _geometry(cell)
    if geometry is None:
        return None
    try:
        x = float(geometry.get("x", "0"))
        y = float(geometry.get("y", "0"))
        width = float(geometry.get("width", "0"))
        height = float(geometry.get("height", "0"))
    except ValueError:
        return None
    return x, y, width, height


def _plain_text(value: str) -> str:
    """Убирает HTML-разметку из подписи, чтобы оценить длину текста."""
    return TAG_RE.sub("", BR_RE.sub(" ", value or "")).strip()


def _contains(outer: tuple[float, float, float, float], inner: tuple[float, float, float, float]) -> bool:
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    return ix >= ox - GRID and iy >= oy - GRID and ix + iw <= ox + ow + GRID and iy + ih <= oy + oh + GRID


def _overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return min(ax + aw, bx + bw) - max(ax, bx) > 1 and min(ay + ah, by + bh) - max(ay, by) > 1


def check_model(model: ET.Element, raw_text: str = "") -> Report:
    """Проверяет модель mxGraphModel и возвращает отчёт с ошибками и предупреждениями."""
    report = Report()

    if raw_text and COMMENT_RE.search(raw_text):
        report.error("xml-comment", "в XML есть комментарии <!-- -->: draw.io их не сохраняет, удалите")

    root_cell = model.find("root")
    if root_cell is None:
        report.error("no-root", "у <mxGraphModel> нет <root>")
        return report

    cells = list(root_cell)
    by_id: dict[str, ET.Element] = {}
    for cell in cells:
        cell_id = cell.get("id", "")
        if not cell_id:
            report.error("cell-without-id", f"ячейка без id (value={cell.get('value', '')[:30]!r})")
            continue
        if cell_id in by_id:
            report.error("duplicate-id", f"id '{cell_id}' встречается дважды", cell_id)
        by_id[cell_id] = cell

    if "0" not in by_id or "1" not in by_id:
        report.error("root-cells", "нет служебных ячеек id=\"0\" и id=\"1\" parent=\"0\"")
    elif by_id["1"].get("parent") != "0":
        report.error("root-cells", "ячейка id=\"1\" должна иметь parent=\"0\"", "1")

    geometries: dict[str, tuple[float, float, float, float]] = {}
    edges: list[ET.Element] = []

    for cell in cells:
        cell_id = cell.get("id", "")
        if cell_id in ("0", "1"):
            continue
        parent = cell.get("parent")
        if parent and parent not in by_id:
            report.error("dangling-parent", f"parent '{parent}' не существует", cell_id)
        value = cell.get("value", "") or ""
        style = cell.get("style", "") or ""
        is_edge = cell.get("edge") == "1"
        is_vertex = cell.get("vertex") == "1"

        if "\n" in value:
            report.warn(
                "newline-in-label",
                "в подписи реальный перевод строки — draw.io его не покажет, используйте &lt;br&gt;",
                cell_id,
            )

        if is_edge:
            edges.append(cell)
            report.edges += 1
            for attr in ("source", "target"):
                ref = cell.get(attr)
                if ref and ref not in by_id:
                    report.error("dangling-edge", f"ребро ссылается на несуществующий {attr}='{ref}'", cell_id)
                elif ref and by_id[ref].get("vertex") != "1":
                    report.warn("edge-to-nonvertex", f"{attr}='{ref}' не является фигурой", cell_id)
            if _geometry(cell) is None:
                report.error("edge-no-geometry", "у ребра нет <mxGeometry relative=\"1\"/>", cell_id)
            if "html=1" not in style.replace(" ", ""):
                report.warn("edge-html", "в стиле ребра нет html=1", cell_id)

        if is_vertex:
            report.nodes += 1
            rect = _rect(cell)
            if rect is None:
                report.error("vertex-no-geometry", "у фигуры нет <mxGeometry> с width/height", cell_id)
                continue
            x, y, width, height = rect
            if width <= 0 or height <= 0:
                report.error("zero-size", f"нулевой размер {width:g}x{height:g}", cell_id)
            if x < 0 or y < 0:
                report.warn("negative-coords", f"отрицательные координаты ({x:g}, {y:g})", cell_id)
            if (x % GRID) or (y % GRID):
                report.info("off-grid", f"координаты ({x:g}, {y:g}) не кратны {GRID:g}", cell_id)
            if "html=1" not in style.replace(" ", ""):
                report.warn("vertex-html", "в стиле фигуры нет html=1 — переносы и <b> не сработают", cell_id)
            geometries[cell_id] = rect

            if not value.strip() and "text" not in style:
                report.labels_missing += 1
                report.warn("empty-label", "у фигуры пустая подпись", cell_id)

            text = _plain_text(value)
            if text:
                per_line = max(1.0, (width - PADDING) / CHARS_PER_LINE)
                lines = max(1.0, (height - PADDING / 2) / LINE_HEIGHT)
                if len(text) > per_line * lines:
                    report.warn(
                        "text-overflow",
                        f"подпись ~{len(text)} символов не влезет в {width:g}x{height:g} "
                        f"(≈{int(per_line * lines)}) — увеличьте блок или сократите текст",
                        cell_id,
                    )

    if raw_text:
        for match in SELF_CLOSING_EDGE_RE.finditer(raw_text):
            snippet = match.group(0)
            edge_id = re.search(r'id="([^"]+)"', snippet)
            report.error(
                "self-closing-edge",
                'ребро записано самозакрытым тегом — нужен дочерний <mxGeometry relative="1"/>',
                edge_id.group(1) if edge_id else "",
            )
        if re.search(r'value="[^"]*\\n[^"]*"', raw_text):
            report.error("literal-newline", "в подписи литерал \\n — используйте &lt;br&gt;")

    _check_siblings(report, cells, by_id, geometries)
    _check_bbox(report, _absolute_rects(by_id, geometries))
    return report


def _absolute_rects(
    by_id: dict[str, ET.Element],
    geometries: dict[str, tuple[float, float, float, float]],
) -> dict[str, tuple[float, float, float, float]]:
    """Пересчитывает координаты фигур в абсолютные: дети контейнеров заданы относительно родителя."""

    def resolve(cell_id: str, depth: int = 0) -> tuple[float, float, float, float] | None:
        if cell_id in absolute:
            return absolute[cell_id]
        rect = geometries.get(cell_id)
        if rect is None:
            return None
        x, y, width, height = rect
        parent = by_id[cell_id].get("parent") if cell_id in by_id else None
        if parent and parent not in ("0", "1") and depth < 32:
            outer = resolve(parent, depth + 1)
            if outer is not None:
                x += outer[0]
                y += outer[1]
        absolute[cell_id] = (x, y, width, height)
        return absolute[cell_id]

    absolute: dict[str, tuple[float, float, float, float]] = {}
    for cell_id in geometries:
        resolve(cell_id)
    return absolute


def _check_siblings(
    report: Report,
    cells: list[ET.Element],
    by_id: dict[str, ET.Element],
    geometries: dict[str, tuple[float, float, float, float]],
) -> None:
    """Предупреждает о фигурах одного контейнера, которые перекрываются."""
    groups: dict[str, list[str]] = {}
    for cell in cells:
        cell_id = cell.get("id", "")
        if cell_id not in geometries or cell.get("vertex") != "1":
            continue
        groups.setdefault(cell.get("parent", "1"), []).append(cell_id)

    for parent, ids in groups.items():
        for index, left in enumerate(ids):
            for right in ids[index + 1 :]:
                a, b = geometries[left], geometries[right]
                if not _overlap(a, b):
                    continue
                if _contains(a, b) or _contains(b, a):
                    continue
                report.warn("overlap", f"фигуры {left} и {right} перекрываются", left)
        if parent not in ("0", "1") and parent in geometries:
            _, _, parent_width, parent_height = geometries[parent]
            outer = (0.0, 0.0, parent_width, parent_height)
            for child in ids:
                if not _contains(outer, geometries[child]):
                    report.warn(
                        "outside-container",
                        f"фигура {child} выходит за границы контейнера {parent}",
                        child,
                    )


def _check_bbox(report: Report, geometries: dict[str, tuple[float, float, float, float]]) -> None:
    """Считает габариты диаграммы (для оценки размера полотна)."""
    if not geometries:
        return
    xs = [x for x, _, _, _ in geometries.values()]
    ys = [y for _, y, _, _ in geometries.values()]
    rights = [x + w for x, _, w, _ in geometries.values()]
    bottoms = [y + h for _, y, _, h in geometries.values()]
    report.bbox = (min(xs), min(ys), max(rights) - min(xs), max(bottoms) - min(ys))


def format_report(report: Report, source: str, show_info: bool = False) -> str:
    """Текстовый отчёт для консоли."""
    lines = [
        f"source: {source}",
        f"nodes: {report.nodes}  edges: {report.edges}  "
        f"size: {report.bbox[2]:g}x{report.bbox[3]:g}  "
        f"errors: {len(report.errors)}  warnings: {len(report.warnings)}",
    ]
    for issue in report.issues:
        if issue.level == "info" and not show_info:
            continue
        lines.append("  " + issue.as_text())
    if report.errors:
        lines.append("FAIL: исправьте ошибки — иначе draw.io покажет пустой холст или оборвёт связи")
    elif report.warnings:
        lines.append("OK с предупреждениями: диаграмма откроется, проверьте отмеченные места")
    else:
        lines.append("OK: XML корректен")
    return "\n".join(lines)


def cmd_check(args: argparse.Namespace) -> int:
    text, source = read_source(args.source)
    try:
        model = resolve_model(text)
    except ET.ParseError as exc:
        print(f"source: {source}\nFAIL: XML не разбирается — {exc}")
        return 1
    except ValueError as exc:
        print(f"source: {source}\nFAIL: {exc}")
        return 1

    report = check_model(model, text)
    if args.json:
        payload = report.as_dict() | {"source": source}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_report(report, source, show_info=args.verbose))
    return 1 if report.errors else 0


def cmd_pack(args: argparse.Namespace) -> int:
    text, source = read_source(args.src)
    try:
        model = resolve_model(text)
    except (ET.ParseError, ValueError) as exc:
        print(f"source: {source}\nFAIL: {exc}")
        return 1

    report = check_model(model, text)
    if report.errors and not args.force:
        print(format_report(report, source, show_info=args.verbose))
        print("файл не записан: есть ошибки (--force записывает всё равно)")
        return 1

    output = Path(args.dst)
    output.parent.mkdir(parents=True, exist_ok=True)
    page_name = args.name or output.stem
    output.write_text(build_mxfile(model, page_name), encoding="utf-8", newline="\n")
    print(f"packed: {output} ({output.stat().st_size} bytes, page '{page_name}')")
    if report.warnings:
        print(f"предупреждений: {len(report.warnings)} (подробности: check {args.src})")
    return 0


def cmd_unpack(args: argparse.Namespace) -> int:
    text = Path(args.src).read_text(encoding="utf-8")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        print(f"FAIL: {args.src} не разбирается — {exc}")
        return 1

    if root.tag == "mxGraphModel":
        page_xml, page_name = text, "mxGraphModel"
    elif root.tag == "mxfile":
        diagrams = root.findall("diagram")
        if not diagrams:
            print("FAIL: в mxfile нет страниц")
            return 1
        if not 0 <= args.page < len(diagrams):
            print(f"FAIL: страница {args.page} не найдена (всего {len(diagrams)})")
            return 1
        diagram = diagrams[args.page]
        page_name = diagram.get("name", f"page-{args.page}")
        model = diagram.find("mxGraphModel")
        if model is not None:
            page_xml = ET.tostring(model, encoding="unicode")
        else:
            page_xml = decompress_payload((diagram.text or "").strip())
    else:
        print(f"FAIL: неизвестный корень <{root.tag}>")
        return 1

    print(f"page: {page_name}")
    write_output(page_xml, args.out)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="drawio_xml.py",
        description="Проверка, упаковка в .drawio и распаковка draw.io XML.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    check = subparsers.add_parser("check", help="проверить XML перед открытием в draw.io")
    check.add_argument("source", nargs="?", default="-", help="файл .xml/.drawio или '-' для stdin")
    check.add_argument("--json", action="store_true", help="машиночитаемый отчёт")
    check.add_argument("--verbose", action="store_true", help="показывать замечания уровня info")
    check.set_defaults(func=cmd_check)

    pack = subparsers.add_parser("pack", help="обернуть mxGraphModel в файл .drawio")
    pack.add_argument("src", help="файл .xml или '-'")
    pack.add_argument("dst", help="выходной .drawio")
    pack.add_argument("--name", help="имя страницы (по умолчанию — имя файла)")
    pack.add_argument("--force", action="store_true", help="записать даже при ошибках проверки")
    pack.add_argument("--verbose", action="store_true")
    pack.set_defaults(func=cmd_pack)

    unpack = subparsers.add_parser("unpack", help="достать страницу .drawio в чистый XML")
    unpack.add_argument("src", help="файл .drawio")
    unpack.add_argument("--page", type=int, default=0, help="индекс страницы (с нуля)")
    unpack.add_argument("--out", help="куда писать XML (по умолчанию stdout)")
    unpack.set_defaults(func=cmd_unpack)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

