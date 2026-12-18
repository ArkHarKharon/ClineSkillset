#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Массовое переименование сессий Cline Desktop штатной командой
`cline history update`.

План — JSON: {"items": [{"id", "started", "new_title"}]} либо
[{"id", "title"}] либо {"<id>": "<title>"}.

Примеры:
    python -X utf8 apply_titles.py titles.json --dry-run
    python -X utf8 apply_titles.py titles.json
    python -X utf8 apply_titles.py --restore titles-backup-apply-20261217-215245.json --dry-run
    python -X utf8 apply_titles.py --restore titles-backup-apply-20261217-215245.json
"""
import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time

DEFAULT_SESSIONS = os.path.join(os.path.expanduser("~"), ".cline", "data", "sessions")
DEFAULT_DELAY = 1.1  # секунд: updated_at растёт вместе со started_at, порядок в списке не едет


def find_cli(explicit=None):
    if explicit:
        return explicit
    env = os.environ.get("CLINE_CLI")
    if env and os.path.exists(env):
        return env
    cands = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Cline", "cline-cli.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Cline", "cline-cli.exe"),
        shutil.which("cline-cli"),
        shutil.which("cline"),
    ]
    for c in cands:
        if c and os.path.exists(c):
            return c
    sys.exit("cline-cli не найден; укажите --cli <путь> или переменную CLINE_CLI")


def build_index(sessions_dir):
    """{session_id: путь к <id>.json} — по всем каталогам сессий."""
    idx = {}
    for name in sorted(os.listdir(sessions_dir)):
        d = os.path.join(sessions_dir, name)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".json") and not fn.endswith(".messages.json") and not fn.endswith(".compaction.json"):
                p = os.path.join(d, fn)
                try:
                    with open(p, encoding="utf-8") as f:
                        j = json.load(f)
                except Exception:
                    continue
                sid = j.get("session_id") or os.path.splitext(fn)[0]
                idx[sid] = p
                break
    return idx


def read_meta(path):
    with open(path, encoding="utf-8") as f:
        j = json.load(f)
    return (j.get("metadata") or {}).get("title"), j.get("status")


def load_plan(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        if isinstance(data.get("items"), list):
            raw = data["items"]
        else:
            raw = [{"id": k, "title": v} for k, v in data.items()]
    elif isinstance(data, list):
        raw = data
    else:
        sys.exit("Непонятный формат плана (ожидается список или объект с items)")
    items = []
    for x in raw:
        sid = x.get("id") or x.get("session_id")
        title = x.get("new_title") or x.get("title")
        if not sid or title is None:
            sys.exit(f"В записи плана нет id/title: {x!r}")
        items.append({"id": sid, "title": title,
                      "started": x.get("started") or x.get("started_at") or ""})
    return items


def cli_update(cli, sid, title):
    p = subprocess.run([cli, "history", "update", "--session-id", sid, "--title", title],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()


def apply_items(items, idx, cli, dry_run, include_running, delay, backup_dir, label):
    backup = []
    updated = skipped = failed = 0
    ordered = sorted(items, key=lambda i: i["started"] or "")
    for x in ordered:
        sid, new = x["id"], x["title"]
        path = idx.get(sid)
        if not path:
            print(f"FAIL  {sid}: сессия не найдена в каталоге сессий")
            failed += 1
            continue
        try:
            cur, status = read_meta(path)
        except Exception as e:
            print(f"FAIL  {sid}: не читается JSON: {e}")
            failed += 1
            continue
        if cur == new:
            skipped += 1
            continue
        if status == "running" and not include_running:
            print(f"SKIP  {sid} (running): {cur!r}")
            skipped += 1
            continue
        if dry_run:
            print(f"PLAN  {sid}: {cur!r} -> {new!r}")
            continue
        rc, out, err = cli_update(cli, sid, new)
        if rc != 0:
            print(f"FAIL  {sid}: rc={rc} out={out!r} err={err!r}")
            failed += 1
            continue
        try:
            got, _ = read_meta(path)
        except Exception as e:
            print(f"FAIL  {sid}: JSON повреждён после обновления: {e}")
            failed += 1
            continue
        if got != new:
            print(f"FAIL  {sid}: заголовок не применился (получено {got!r})")
            failed += 1
            continue
        backup.append({"id": sid, "title": cur})
        updated += 1
        print(f"OK    {sid}: {cur!r} -> {new!r}")
        if delay:
            time.sleep(delay)

    if backup and not dry_run:
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        bp = os.path.join(backup_dir, f"titles-backup-{label}-{stamp}.json")
        with open(bp, "w", encoding="utf-8") as f:
            json.dump(backup, f, ensure_ascii=False, indent=1)
        print("backup:", bp)
    print(f"summary[{label}]: updated={updated} skipped={skipped} failed={failed}")
    return failed


def main():
    ap = argparse.ArgumentParser(description="Переименование сессий Cline Desktop через cline history update")
    ap.add_argument("plan", nargs="?", help="JSON-план (см. docstring)")
    ap.add_argument("--restore", metavar="BACKUP_JSON", help="вернуть заголовки из бэкапа")
    ap.add_argument("--dry-run", action="store_true", help="только показать, что будет изменено")
    ap.add_argument("--include-running", action="store_true",
                    help="не пропускать сессии со status=running (по умолчанию пропускаются)")
    ap.add_argument("--delay", type=float, default=DEFAULT_DELAY,
                    help=f"пауза между сессиями, с (по умолчанию {DEFAULT_DELAY})")
    ap.add_argument("--cli", help="путь к cline-cli.exe (по умолчанию $CLINE_CLI или автопоиск)")
    ap.add_argument("--sessions-dir", default=DEFAULT_SESSIONS, help="каталог сессий")
    ap.add_argument("--backup-dir", help="куда писать бэкап (по умолчанию рядом с планом)")
    a = ap.parse_args()

    if not a.restore and not a.plan:
        sys.exit("Укажите план (titles.json) или --restore <backup.json>")
    if a.restore and a.plan:
        sys.exit("Либо план, либо --restore — не одновременно")
    if not os.path.isdir(a.sessions_dir):
        sys.exit(f"Каталог сессий не найден: {a.sessions_dir}")

    src = a.restore or a.plan
    items = load_plan(src)
    label = "restore" if a.restore else "apply"
    backup_dir = a.backup_dir or os.path.dirname(os.path.abspath(src)) or os.getcwd()
    cli = find_cli(a.cli)
    idx = build_index(a.sessions_dir)

    if a.dry_run:
        print(f"[dry-run] plan={src} items={len(items)} cli={cli}")
    rc = apply_items(items, idx, cli, a.dry_run, a.include_running, a.delay, backup_dir, label)
    return 1 if rc else 0


if __name__ == "__main__":
    sys.exit(main())

