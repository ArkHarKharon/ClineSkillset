"""Рендер Mermaid-диаграммы в PNG/SVG/PDF через @mermaid-js/mermaid-cli.

    python render_mermaid_png.py schema.mmd                    # -> schema.png рядом
    python render_mermaid_png.py schema.mmd -o out.png --scale 3

Официальный draw.io tool-сервер PNG не отдаёт, но Mermaid-источник можно
отрендерить напрямую. Скрипт находит установленный Chrome/Edge и передаёт его
puppeteer'у, поэтому Chromium (~200 МБ) не скачивается.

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
    config = {
        "executablePath": str(browser),
        "headless": True,
        "args": ["--no-sandbox", "--disable-setuid-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
    }
    config_path = Path(tempfile.gettempdir()) / "mmdc-puppeteer-config.json"
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    package = os.environ.get("MMDC_PACKAGE", "@mermaid-js/mermaid-cli")
    command = [npx, "-y", package, "-i", str(source), "-o", str(out),
               "-p", str(config_path), "-s", str(args.scale), "-b", args.background]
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
    if size < 2000:
        print("WARNING: файл подозрительно мал — проверьте исходник (возможно, пустая диаграмма)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
