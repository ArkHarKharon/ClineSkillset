"""CLI-обёртка над официальным draw.io MCP-сервером (@drawio/mcp, v1.13.1).

    python drawio_mcp.py tools
    python drawio_mcp.py open-xml doc.xml --post-layout elk
    python drawio_mcp.py open-mermaid flow.mmd --post-layout elk
    python drawio_mcp.py search "aws lambda" --limit 5
    python drawio_mcp.py reference xml --out xml-reference.md
    python drawio_mcp.py pages diagram.drawio
    python drawio_mcp.py get-page diagram.drawio 0 --out page.xml
    python drawio_mcp.py set-page diagram.drawio 0 page.xml

Сервер не нужен как MCP-подключение: скрипт сам запускает `npx -y @drawio/mcp`
по stdio и вызывает инструменты по JSON-RPC. Требуется Node.js >= 18.

Своя команда запуска (локальный клон, другой пакет):
    set DRAWIO_MCP_CMD=node C:\\drawio-mcp\\mcp-tool-server\\src\\index.js
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from drawio_xml import check_model, format_report, read_source, resolve_model, write_output

PROTOCOL_VERSION = "2024-11-05"
DEFAULT_COMMAND = ["npx", "-y", "@drawio/mcp"]


class McpError(RuntimeError):
    """Ошибка запуска сервера или ответа инструмента."""


class McpClient:
    """Минимальный stdio-клиент MCP: initialize, tools/list, tools/call."""

    def __init__(self, command: list[str] | None = None, timeout: float = 180.0) -> None:
        self.command = command or _default_command()
        self.timeout = timeout
        self._proc: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._stderr: list[str] = []
        self._next_id = 0

    def __enter__(self) -> "McpClient":
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def start(self) -> None:
        if self._proc is not None:
            return
        self._proc = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()
        self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "cline-drawio-skill", "version": "1.0"},
            },
        )
        self.notify("notifications/initialized", {})

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()

    @property
    def stderr_text(self) -> str:
        return "".join(self._stderr).strip()

    def _read_stdout(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        for line in self._proc.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _read_stderr(self) -> None:
        assert self._proc is not None and self._proc.stderr is not None
        for line in self._proc.stderr:
            self._stderr.append(line)

    def _send(self, payload: dict) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise McpError("MCP-сервер не запущен")
        self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()

    def notify(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: dict, timeout: float | None = None) -> dict:
        self._next_id += 1
        request_id = self._next_id
        self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        deadline = time.time() + (timeout or self.timeout)
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise McpError(f"таймаут ожидания ответа на {method}")
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty:
                raise McpError(f"таймаут ожидания ответа на {method}") from None
            if line is None:
                raise McpError(
                    "сервер закрыл соединение. stderr:\n" + (self.stderr_text or "<пусто>")
                )
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if message.get("id") != request_id:
                continue
            if "error" in message:
                error = message["error"]
                raise McpError(f"{error.get('message', error)} (code {error.get('code')})")
            return message.get("result", {})

    def list_tools(self) -> list[dict]:
        return self.request("tools/list", {}).get("tools", [])

    def call_tool(self, name: str, arguments: dict) -> tuple[str, bool]:
        """Возвращает текст ответа инструмента и признак ошибки."""
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        parts = []
        for item in result.get("content", []):
            if item.get("type") == "text":
                parts.append(item.get("text", ""))
            else:
                parts.append(json.dumps(item, ensure_ascii=False))
        if result.get("structuredContent") and not parts:
            parts.append(json.dumps(result["structuredContent"], ensure_ascii=False, indent=2))
        return "\n".join(parts), bool(result.get("isError"))


def _content(path: str) -> str:
    """Читает содержимое диаграммы из файла или stdin."""
    text, _ = read_source(path)
    return text


def _validate(text: str, label: str = "черновик") -> str | None:
    """Проверяет XML локально; возвращает текст отчёта, если есть ошибки."""
    try:
        model = resolve_model(text)
    except Exception as exc:  # noqa: BLE001 — сообщение важно как есть
        return f"FAIL: XML не разбирается — {exc}"
    report = check_model(model, text)
    if report.errors:
        return format_report(report, label)
    return None


def _run_tool(name: str, arguments: dict) -> int:
    """Вызывает инструмент MCP и печатает ответ."""
    try:
        with McpClient() as client:
            text, is_error = client.call_tool(name, arguments)
    except McpError as exc:
        print(f"MCP error: {exc}", file=sys.stderr)
        return 2
    if text:
        print(text)
    return 1 if is_error else 0


def cmd_tools(args: argparse.Namespace) -> int:
    try:
        with McpClient() as client:
            tools = client.list_tools()
    except McpError as exc:
        print(f"MCP error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(tools, ensure_ascii=False, indent=2))
        return 0
    for tool in tools:
        schema = tool.get("inputSchema", {}) or {}
        required = set(schema.get("required", []))
        params = ", ".join(
            f"{name}{'*' if name in required else ''}"
            for name in (schema.get("properties", {}) or {})
        )
        summary = " ".join((tool.get("description") or "").split())
        print(f"{tool.get('name')}({params})")
        print(f"    {summary[:160]}")
    return 0


def _open_arguments(args: argparse.Namespace, text: str) -> dict:
    arguments: dict = {"content": text}
    if getattr(args, "post_layout", False):
        arguments["postLayout"] = "elk"
    if getattr(args, "direction", None):
        arguments["direction"] = args.direction
    if getattr(args, "routing", False):
        arguments["routing"] = "libavoid"
    if getattr(args, "lightbox", False):
        arguments["lightbox"] = True
    if getattr(args, "dark", None):
        arguments["dark"] = args.dark
    return arguments


def cmd_open_xml(args: argparse.Namespace) -> int:
    text = _content(args.source)
    problem = _validate(text, args.source)
    if problem:
        print(problem, file=sys.stderr)
        if not args.force:
            print("диаграмма не открыта: исправьте ошибки или добавьте --force", file=sys.stderr)
            return 1
    return _run_tool("open_drawio_xml", _open_arguments(args, text))


def cmd_open_mermaid(args: argparse.Namespace) -> int:
    return _run_tool("open_drawio_mermaid", _open_arguments(args, _content(args.source)))


def cmd_open_csv(args: argparse.Namespace) -> int:
    return _run_tool("open_drawio_csv", _open_arguments(args, _content(args.source)))


def cmd_reference(args: argparse.Namespace) -> int:
    try:
        with McpClient() as client:
            text, is_error = client.call_tool("get_drawio_reference", {"format": args.format})
    except McpError as exc:
        print(f"MCP error: {exc}", file=sys.stderr)
        return 2
    if is_error:
        print(text, file=sys.stderr)
        return 1
    write_output(text, args.out)
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    return _run_tool("search_shapes", {"query": args.query, "limit": args.limit})


def _default_command() -> list[str]:
    """Команда запуска сервера: DRAWIO_MCP_CMD или `npx -y @drawio/mcp`."""
    override = os.environ.get("DRAWIO_MCP_CMD")
    if override:
        return shlex.split(override, posix=False)
    npx = shutil.which("npx") or "npx"
    return [npx, *DEFAULT_COMMAND[1:]]


def cmd_pages(args: argparse.Namespace) -> int:
    return _run_tool("list_pages", {"path": args.path})


def cmd_get_page(args: argparse.Namespace) -> int:
    """Читает страницу .drawio через MCP и сохраняет XML в файл."""
    try:
        with McpClient() as client:
            text, is_error = client.call_tool("get_page", {"path": args.path, "page": args.page})
    except McpError as exc:
        print(f"MCP error: {exc}", file=sys.stderr)
        return 2
    if is_error:
        print(text, file=sys.stderr)
        return 1
    write_output(text, args.out)
    return 0


def cmd_set_page(args: argparse.Namespace) -> int:
    """Заменяет страницу .drawio, предварительно проверив XML локально."""
    text = _content(args.src)
    problem = _validate(text, args.src)
    if problem:
        print(problem, file=sys.stderr)
        if not args.force:
            print("страница не записана: исправьте ошибки или добавьте --force", file=sys.stderr)
            return 1
    return _run_tool("set_page", {"path": args.path, "page": args.page, "content": text})


def cmd_call(args: argparse.Namespace) -> int:
    """Произвольный вызов инструмента: --args '{"format": "xml"}'."""
    try:
        arguments = json.loads(args.arguments) if args.arguments else {}
    except json.JSONDecodeError as exc:
        print(f"--args должен быть JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(arguments, dict):
        print("--args должен быть JSON-объектом", file=sys.stderr)
        return 2
    return _run_tool(args.tool, arguments)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="drawio_mcp.py",
        description="Вызов инструментов официального draw.io MCP-сервера (@drawio/mcp) по stdio.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    tools = subparsers.add_parser("tools", help="список инструментов и их параметров")
    tools.add_argument("--json", action="store_true")
    tools.set_defaults(func=cmd_tools)

    def add_open_flags(
        sub: argparse.ArgumentParser, layout: bool = True, routing: bool = True
    ) -> None:
        sub.add_argument("source", help="файл с диаграммой или '-' для stdin")
        if layout:
            sub.add_argument(
                "--post-layout",
                action="store_true",
                help="перекомпоновка ELK (для схем процессов и деревьев)",
            )
            sub.add_argument(
                "--direction",
                choices=["vertical", "horizontal"],
                help="направление потока для --post-layout",
            )
        if routing:
            sub.add_argument(
                "--routing",
                action="store_true",
                help="обход препятствий libavoid (для ручной раскладки)",
            )
        sub.add_argument("--lightbox", action="store_true", help="только просмотр, без правки")
        sub.add_argument("--dark", choices=["auto", "true", "false"], help="тёмная тема")
        sub.add_argument("--force", action="store_true", help="открыть даже при ошибках проверки")

    open_xml = subparsers.add_parser("open-xml", help="открыть draw.io XML в редакторе")
    add_open_flags(open_xml)
    open_xml.set_defaults(func=cmd_open_xml)

    open_mermaid = subparsers.add_parser("open-mermaid", help="открыть Mermaid-схему в редакторе")
    add_open_flags(open_mermaid, routing=False)
    open_mermaid.set_defaults(func=cmd_open_mermaid)

    open_csv = subparsers.add_parser("open-csv", help="открыть диаграмму из CSV")
    add_open_flags(open_csv, layout=False, routing=False)
    open_csv.set_defaults(func=cmd_open_csv)

    reference = subparsers.add_parser(
        "reference", help="полный справочник draw.io по XML или Mermaid"
    )
    reference.add_argument("format", choices=["xml", "mermaid"])
    reference.add_argument("--out", help="сохранить в файл (по умолчанию stdout)")
    reference.set_defaults(func=cmd_reference)

    search = subparsers.add_parser("search", help="поиск фигур по библиотеке draw.io")
    search.add_argument("query", help="ключевые слова: 'aws lambda', 'cisco router', 'pid valve'")
    search.add_argument("--limit", type=int, default=10, help="сколько результатов (по умолчанию 10)")
    search.set_defaults(func=cmd_search)

    pages = subparsers.add_parser("pages", help="список страниц локального .drawio")
    pages.add_argument("path")
    pages.set_defaults(func=cmd_pages)

    get_page = subparsers.add_parser("get-page", help="прочитать страницу .drawio")
    get_page.add_argument("path")
    get_page.add_argument("page")
    get_page.add_argument("--out", help="куда писать XML")
    get_page.set_defaults(func=cmd_get_page)

    set_page = subparsers.add_parser("set-page", help="заменить страницу .drawio")
    set_page.add_argument("path")
    set_page.add_argument("page")
    set_page.add_argument("src", help="файл с новым mxGraphModel или '-'")
    set_page.add_argument("--force", action="store_true")
    set_page.set_defaults(func=cmd_set_page)

    call = subparsers.add_parser("call", help="произвольный вызов инструмента")
    call.add_argument("tool", help="имя инструмента MCP")
    call.add_argument("--args", default="{}", help="JSON-объект аргументов")
    call.set_defaults(func=cmd_call)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except McpError as exc:
        print(f"MCP error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
