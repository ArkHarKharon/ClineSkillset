#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Аудит имён (заголовков) сессий Cline Desktop. Только чтение.

Примеры:
    python -X utf8 session_audit.py
    python -X utf8 session_audit.py --generic
    python -X utf8 session_audit.py --json --out audit.json
    python -X utf8 session_audit.py --details session_1792423802402_bl5jq
    python -X utf8 session_audit.py --generic --details
"""
import argparse
import collections
import json
import os
import re
import sys

DEFAULT_SESSIONS = os.path.join(os.path.expanduser("~"), ".cline", "data", "sessions")

BOILER_RE = re.compile(
    r"^(?:прочитай|читай|прочти|прочитай\s+файлы|прочитай\s+@|читай\s+memory)\b", re.I)
GENERIC_WORDS = {
    "gui", "план", "планирование", "отчет", "отчёт", "memory bank", "читай", "ui",
    "шаблон", "github", "переезд", "дебаг", "старт", "начало", "тест", "тесты",
}
GENERIC_MAX_LEN = 28
AUTO_TRUNCATE_LEN = 120


def session_dirs(root):
    return [os.path.join(root, n) for n in sorted(os.listdir(root))
            if os.path.isdir(os.path.join(root, n))]


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def content_text(content):
    if isinstance(content, str):
        return content
    parts = []
    if isinstance(content, list):
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text":
                parts.append(b.get("text") or "")
    return " ".join(parts)


def clean_text(s):
    s = re.sub(r"<hook_context[^>]*>.*?</hook_context>", " ", s or "", flags=re.S)
    s = re.sub(r"</?user_input[^>]*>", " ", s)
    s = re.sub(r"<[^>]{0,200}>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_session(d):
    """Запись о сессии из `<id>/<id>.json` (плюс путь к транскрипту)."""
    name = os.path.basename(d)
    rec = {"dir": d, "dir_name": name, "id": name, "started": None, "status": None,
           "cwd": "", "title": "", "prompt": "", "meta_path": None, "messages_path": None}
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json") and not fn.endswith(".messages.json") and not fn.endswith(".compaction.json"):
            p = os.path.join(d, fn)
            j = read_json(p)
            md = j.get("metadata") or {}
            rec.update({
                "id": j.get("session_id") or name,
                "started": j.get("started_at"),
                "status": j.get("status"),
                "cwd": j.get("cwd") or "",
                "title": md.get("title") or "",
                "prompt": clean_text(j.get("prompt") or ""),
                "meta_path": p,
            })
            mp = j.get("messages_path")
            if not mp or not os.path.exists(mp):
                cand = os.path.join(d, fn.replace(".json", ".messages.json"))
                mp = cand if os.path.exists(cand) else None
            rec["messages_path"] = mp
            break
    return rec


def project_of(cwd):
    c = (cwd or "").replace("/", "\\").rstrip("\\")
    parts = c.split("\\")
    return parts[-1] if parts and parts[-1] else c


def flags_for(rec, dup_count):
    flags = []
    t = (rec.get("title") or "").strip()
    if not t:
        flags.append("пусто")
    if len(t) >= AUTO_TRUNCATE_LEN:
        flags.append("обрезан(120)")
    if "@" in t:
        flags.append("@файл")
    if BOILER_RE.match(t) or t.lower() in GENERIC_WORDS:
        flags.append("шаблон")
    if dup_count > 1:
        flags.append(f"дубль x{dup_count}")
    return flags


def read_transcript(rec, user_tail=5, assist_count=2):
    mp = rec.get("messages_path")
    if not mp:
        return {"n_msgs": 0, "user_tail": [], "assistant": []}
    try:
        mj = read_json(mp)
        arr = mj if isinstance(mj, list) else (mj.get("messages") or [])
    except Exception as e:
        return {"n_msgs": None, "error": str(e), "user_tail": [], "assistant": []}
    users, assists = [], []
    for m in arr:
        role = m.get("role")
        txt = clean_text(content_text(m.get("content")))
        if not txt:
            continue
        if role == "user":
            if txt.startswith("The user has answered") or txt.startswith("hook_context"):
                continue
            users.append(txt)
        elif role == "assistant" and len(txt) > 120:
            t = re.sub(r"DSML|tool_calls|invoke name=|parameter name=", " ", txt).strip()
            if len(t) > 120:
                assists.append(t)
    return {"n_msgs": len(arr), "user_tail": users[-user_tail:], "assistant": assists[:assist_count]}


def print_table(rows, generic_only=False):
    for r in rows:
        if generic_only and not r["flags"]:
            continue
        proj = project_of(r["cwd"])[:24]
        fl = ", ".join(r["flags"])
        print(f"{str(r['started'])[:16]:16} | {str(r['status'] or '?'):8} | "
              f"{proj:24} | {r['title'][:80]} | {fl}")


def main():
    ap = argparse.ArgumentParser(description="Аудит имён сессий Cline Desktop (только чтение)")
    ap.add_argument("--sessions-dir", default=DEFAULT_SESSIONS,
                    help=f"каталог сессий (по умолчанию {DEFAULT_SESSIONS})")
    ap.add_argument("--json", action="store_true", help="вывести таблицу как JSON")
    ap.add_argument("--out", metavar="FILE", help="сохранить JSON-выгрузку в файл")
    ap.add_argument("--generic", action="store_true", help="показать только подозрительные имена")
    ap.add_argument("--details", nargs="*", default=None, metavar="SESSION_ID",
                    help="показать контекст (промпт, последние сообщения, ответы ассистента); "
                         "без id — все подходящие (с --generic - только подозрительные)")
    a = ap.parse_args()

    root = a.sessions_dir
    if not os.path.isdir(root):
        sys.exit(f"Каталог сессий не найден: {root}")

    recs = [load_session(d) for d in session_dirs(root)]
    dup = collections.Counter((r["title"] or "").strip() for r in recs if (r["title"] or "").strip())
    for r in recs:
        t = (r["title"] or "").strip()
        r["flags"] = flags_for(r, dup.get(t, 0))

    if a.json or a.out:
        payload = [{k: r[k] for k in ("id", "started", "status", "cwd", "title", "prompt", "flags")}
                   for r in recs]
        out = json.dumps(payload, ensure_ascii=False, indent=1)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(out)
        if a.json:
            print(out)
        elif a.out:
            print(f"sessions: {len(payload)} -> {a.out}")

    if a.details is not None:
        target_ids = set(a.details)
        picked = []
        for r in recs:
            if target_ids:
                if r["id"] in target_ids or r["dir_name"] in target_ids:
                    picked.append(r)
            elif a.generic:
                if r["flags"]:
                    picked.append(r)
            else:
                picked.append(r)
        for r in picked:
            tr = read_transcript(r)
            print("=" * 100)
            print(f"{r['id']} | {str(r['started'])[:16]} | {project_of(r['cwd'])} | "
                  f"msgs={tr.get('n_msgs')} | title={r['title']!r}")
            print(f"  PROMPT: {r['prompt'][:500]}")
            for u in tr.get("user_tail", []):
                print(f"  USER  : {u[:300]}")
            for s in tr.get("assistant", []):
                print(f"  ASSIST: {s[:300]}")
    elif not a.json:
        print_table(recs, generic_only=a.generic)
        bad = sum(1 for r in recs if r["flags"])
        print(f"\nsessions: {len(recs)}; with flags: {bad}")


if __name__ == "__main__":
    main()

