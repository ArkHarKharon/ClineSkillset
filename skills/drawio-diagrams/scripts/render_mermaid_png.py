"""Рендер Mermaid-диаграммы в PNG/SVG/PDF через @mermaid-js/mermaid-cli.

    python render_mermaid_png.py schema.mmd                    # -> schema.png рядом
    python render_mermaid_png.py schema.mmd -o out.png --scale 3
    python render_mermaid_png.py schema.mmd --font-size 24 --wrapping-width 420 \
        --page-width 165 -o fig.png

Официальный draw.io tool-сервер PNG не отдаёт, но Mermaid-источник можно
отрендерить напрямую. Скрипт находит установленный Chrome/Edge и передаёт его
puppeteer'у, поэтому Chromium (~200 МБ) не скачивается.

Настройки раскладки (передаются mmdc через JSON-конфиг):
    --font-size       кегль подписей, px (по умолчанию у Mermaid 16)
    --font-family     семейство шрифта («Times New Roman» для документов)
    --wrapping-width  ширина переноса подписи, px (по умолчанию 200 — рвёт слова)
    --curve           форма связей: basis | linear | step (step — «как в ГОСТ»)
    --page-width      ширина полосы набора, мм: скрипт считает кегль на странице
    --max-height-mm   предельная высота рисунка на странице (по умолчанию 190)
    --min-pt          минимальный кегль на странице (по умолчанию 8)

Переопределения:
    MMDC_BROWSER — путь к chrome.exe/msedge.exe
    MMDC_PACKAGE — npm-пакет (по умолчанию @mermaid-js/mermaid-cli)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

BROWSER_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)


def find_browser(explicit: str | None = None) -> Path:
    """Ищет Chromium-браузер: аргумент, переменная окружения, типовые пути, PATH."""
    candidates = [explicit, os.environ.get("MMDC_BROWSER"), *BROWSER_CANDIDATES]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if path.is_file():
            return path
    for name in ("chrome", "chrome.exe", "msedge", "msedge.exe", "chromium"):
        found = shutil.which(name)
        if found:
            return Path(found)
    raise SystemExit(
        "Не найден Chrome/Edge/Chromium. Укажите путь: set MMDC_BROWSER=C:\\path\\chrome.exe"
    )


def png_size(path: Path) -> tuple[int, int] | None:
    """Ширина и высота PNG из заголовка IHDR (для проверки результата)."""
    try:
        with path.open("rb") as handle:
            header = handle.read(24)
    except OSError:
        return None
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", header[16:24])


def merge_config(base: dict, extra: dict) -> dict:
    """Рекурсивно накладывает ``extra`` на ``base`` (конфиг Mermaid)."""
    result = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_config(result[key], value)
        else:
            result[key] = value
    return result


def load_mermaid_config(value: str) -> dict:
    """Читает mermaid-конфиг: JSON-строка, путь к файлу или ``@путь``.

    На Windows PowerShell срезает кавычки у аргумента с JSON, поэтому файл
    (``--mermaid-config cfg.json``) надёжнее строки — так и написано в SKILL.md.
    """
    text = value.strip()
    path = Path(text[1:]) if text.startswith("@") else Path(text)
    if path.is_file():
        text = path.read_text(encoding="utf-8")
    elif value.strip().startswith("@"):
        raise SystemExit(f"FAIL: файл конфига не найден: {path}")

    try:
        config = json.loads(text)
    except json.JSONDecodeError as error:
        raise SystemExit(
            f"FAIL: --mermaid-config не разбирается как JSON ({error}); "
            "в Windows передайте файл: --mermaid-config cfg.json"
        )
    if not isinstance(config, dict):
        raise SystemExit("FAIL: --mermaid-config должен быть JSON-объектом")
    return config


def mermaid_config(args) -> dict:
    """Собирает mermaid-конфиг из флагов раскладки (передаётся mmdc через ``-c``).

    Базой служит ``--mermaid-config`` (произвольный JSON: цвета, ``themeCSS``,
    ``htmlLabels``), явные флаги ``--font-size`` / ``--wrapping-width`` /
    ``--curve`` накладываются сверху.

    Важно: директива ``%%{init: ...}%%`` внутри ``.mmd`` имеет приоритет над
    этим конфигом — если кегль задан в файле, флаг ``--font-size`` не подействует.
    """
    config: dict = {}
    if args.mermaid_config:
        config = merge_config(config, load_mermaid_config(args.mermaid_config))

    theme_vars: dict = {}
    if args.font_size:
        theme_vars["fontSize"] = f"{args.font_size}px"
    if args.font_family:
        theme_vars["fontFamily"] = args.font_family
    if theme_vars:
        config["themeVariables"] = merge_config(config.get("themeVariables", {}), theme_vars)

    flowchart: dict = {}
    if args.wrapping_width:
        flowchart["wrappingWidth"] = args.wrapping_width
    if args.curve:
        flowchart["curve"] = args.curve
    if flowchart:
        config["flowchart"] = merge_config(config.get("flowchart", {}), flowchart)
    return config


def report_legibility(out: Path, args, dimensions: tuple[int, int] | None) -> None:
    """Печатает, каким рисунок станет на странице, и ловит нечитаемые варианты.

    Кегль на странице: ``page_width · font_px / width_px``, где ``font_px`` —
    кегль из ``--font-size``, умноженный на ``--scale``. ``--scale`` сам по себе
    кегль не меняет (он только повышает разрешение), поэтому в формуле он нужен
    лишь как множитель к размеру шрифта в пикселях PNG.
    """
    if dimensions is None:
        return
    width_px, height_px = dimensions
    if not args.page_width:
        return

    height_mm = args.page_width * height_px / width_px
    parts = [f"на странице {args.page_width:g} мм: {args.page_width:g}\u00d7{height_mm:.0f} мм"]
    pt = None
    if args.font_size:
        text_mm = args.page_width * args.font_size * args.scale / width_px
        pt = text_mm / 0.3528
        parts.append(f"кегль \u2248 {pt:.1f} pt")
    print(", ".join(parts))

    if height_mm > args.max_height_mm:
        print(
            f"WARNING: высота {height_mm:.1f} мм > {args.max_height_mm:g} мм "
            "\u2014 рисунок не влезет в полосу набора: сократите число уровней "
            "или смените тип схемы"
        )
    if pt is not None and pt < args.min_pt:
        print(
            f"WARNING: кегль \u2248 {pt:.1f} pt < {args.min_pt:g} pt \u2014 поднимите "
            "--font-size, сократите подписи или уменьшите число колонок"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="render_mermaid_png.py",
        description="Mermaid → PNG/SVG/PDF через @mermaid-js/mermaid-cli (без скачивания Chromium).",
    )
    parser.add_argument("source", help="файл .mmd или '-' для stdin")
    parser.add_argument("-o", "--out", help="выходной файл (по умолчанию рядом с исходником)")
    parser.add_argument("--scale", type=float, default=2.0, help="масштаб, по умолчанию 2")
    parser.add_argument("--width", type=int, help="ширина полотна, px")
    parser.add_argument("--background", default="white", help="цвет фона (white | transparent | #rrggbb)")
    parser.add_argument("--theme", choices=["default", "forest", "dark", "neutral"], help="тема Mermaid")
    parser.add_argument("--browser", help="путь к chrome.exe/msedge.exe")
    parser.add_argument("--timeout", type=float, default=300.0, help="таймаут рендера, с")
    parser.add_argument("--font-size", type=int, help="кегль подписей, px (у Mermaid по умолчанию 16)")
    parser.add_argument("--font-family", help="семейство шрифта подписей, например 'Times New Roman'")
    parser.add_argument("--wrapping-width", type=int, help="ширина переноса подписи, px (по умолчанию 200)")
    parser.add_argument("--curve", choices=["basis", "linear", "step"], help="форма связей flowchart")
    parser.add_argument("--mermaid-config", help="доп. mermaid-конфиг строкой JSON (цвета, themeCSS); флаги важнее")
    parser.add_argument("--page-width", type=float, help="ширина полосы набора, мм — для отчёта о кегле")
    parser.add_argument("--max-height-mm", type=float, default=190.0, help="предельная высота рисунка, мм")
    parser.add_argument("--min-pt", type=float, default=8.0, help="минимальный кегль на странице, pt")
    args = parser.parse_args(argv)

    if args.source == "-":
        text = sys.stdin.read()
        stem = Path("stdin")
        workdir = Path(tempfile.mkdtemp(prefix="mmdc-"))
        source = workdir / "stdin.mmd"
        source.write_text(text, encoding="utf-8")
    else:
        source = Path(args.source)
        if not source.is_file():
            print(f"FAIL: файл не найден — {source}", file=sys.stderr)
            return 2
        stem = source.with_suffix("")

    out = Path(args.out) if args.out else stem.with_suffix(".png")

    npx = shutil.which("npx")
    if not npx:
        print("FAIL: не найден npx (нужен Node.js >= 18)", file=sys.stderr)
        return 2

    browser = find_browser(args.browser)
    puppeteer_config = {
        "executablePath": str(browser),
        "headless": True,
        "args": ["--no-sandbox", "--disable-setuid-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
    }
    config_path = Path(tempfile.gettempdir()) / "mmdc-puppeteer-config.json"
    config_path.write_text(json.dumps(puppeteer_config, indent=2), encoding="utf-8")

    mermaid_cfg = mermaid_config(args)
    mermaid_cfg_path = None
    if mermaid_cfg:
        mermaid_cfg_path = Path(tempfile.gettempdir()) / "mmdc-mermaid-config.json"
        mermaid_cfg_path.write_text(json.dumps(mermaid_cfg, indent=2), encoding="utf-8")

    package = os.environ.get("MMDC_PACKAGE", "@mermaid-js/mermaid-cli")
    command = [npx, "-y", package, "-i", str(source), "-o", str(out),
               "-p", str(config_path), "-s", str(args.scale), "-b", args.background]
    if mermaid_cfg_path:
        command += ["-c", str(mermaid_cfg_path)]
    if args.width:
        command += ["-w", str(args.width)]
    if args.theme:
        command += ["-t", args.theme]

    env = os.environ.copy()
    env["PUPPETEER_SKIP_DOWNLOAD"] = "true"
    env["PUPPETEER_SKIP_CHROMIUM_DOWNLOAD"] = "true"

    print(f"render: {source} -> {out} ({browser.name}, scale {args.scale:g})")
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=args.timeout, env=env
        )
    except subprocess.TimeoutExpired:
        print(f"FAIL: рендер не уложился в {args.timeout:g} с (первый запуск качает mermaid-cli)", file=sys.stderr)
        return 2

    if result.returncode != 0 or not out.is_file():
        print("FAIL: mermaid-cli вернул ошибку", file=sys.stderr)
        tail = (result.stderr or result.stdout or "").strip().splitlines()[-15:]
        print("\n".join(tail), file=sys.stderr)
        return 1

    size = out.stat().st_size
    dimensions = png_size(out) if out.suffix.lower() == ".png" else None
    shape = f", {dimensions[0]}x{dimensions[1]} px" if dimensions else ""
    print(f"written: {out} ({size} bytes{shape})")
    if args.font_size and "%%{init" in source.read_text(encoding="utf-8"):
        print(
            "NOTE: в .mmd есть директива %%{init}%% — она приоритетнее флагов, "
            "поэтому кегль из --font-size и его оценка ниже могут не совпасть с файлом"
        )
    report_legibility(out, args, dimensions)
    if size < 2000:
        print("WARNING: файл подозрительно мал — проверьте исходник (возможно, пустая диаграмма)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
