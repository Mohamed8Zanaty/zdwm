#!/usr/bin/python3
"""zdwm notifications panel."""

import html
import json
import os
import re
import shutil
import subprocess as sp
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state") / (
    "zdwm" if "ZDWM_GEN" in os.environ else "zanaty-dwm"
)
THEME = (
    Path(os.environ["ZDWM_GEN"]) / "launcher.rasi"
    if "ZDWM_GEN" in os.environ
    else ROOT / "config/rofi/emerald.rasi"
)
SELF = Path(__file__).resolve()


def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def ctl(*args):
    p = sp.run(
        ["dunstctl", *args], capture_output=True, timeout=4, encoding="utf8", errors="replace"
    )
    check(p.returncode == 0, p.stderr.strip() or "Dunst command failed: " + args[0])
    return p.stdout.strip()


def paused():
    state = ctl("is-paused").lower()
    check(state in ("true", "false"), "Cannot read Dunst status")
    return state == "true"


def menu(title, rows, pos=0):
    style = (
        "window { location: northeast; anchor: northeast; x-offset: -12px; y-offset: 40px; width: calc(65ch min 94%); } "
        "listview { columns: 1; lines: " + str(min(len(rows), 11)) + "; fixed-height: false; } "
        'entry { placeholder: "Search notifications…"; }'
    )
    p = sp.run(
        [
            "rofi",
            "-dmenu",
            "-no-markup-rows",
            "-no-custom",
            "-no-auto-select",
            "-i",
            "-format",
            "i",
            "-selected-row",
            str(pos),
            "-theme",
            THEME,
            "-theme-str",
            style,
            "-p",
            title,
        ],
        input="\n".join(rows) + "\n",
        stdout=sp.PIPE,
        encoding="utf8",
    )
    if p.returncode == 1:
        return None
    check(p.returncode == 0 and p.stdout.strip().isdigit(), "Unable to open Rofi")
    n = int(p.stdout)
    check(n < len(rows), "Invalid row")
    return n


def clean(s):
    s = html.unescape(re.sub(r"</?(?:b|i|u|a|img|span|br)\b[^>]*>", " ", str(s), flags=re.I))
    return " ".join("".join(c if c.isprintable() else " " for c in s).split())


def unwrap(v):
    while isinstance(v, dict) and "data" in v:
        v = v["data"]
    return v


def history():
    data = unwrap(json.loads(ctl("history")))
    while isinstance(data, list) and len(data) == 1 and isinstance(data[0], list):
        data = data[0]
    check(isinstance(data, list), "Unknown Dunst history format")
    out = []
    for row in data:
        if not isinstance(row, dict):
            continue
        item = {k: unwrap(v) for k, v in row.items()}
        nid = str(item.get("id", ""))
        app = clean(item.get("appname") or item.get("app_name") or "Notification")
        title = clean(item.get("summary", ""))
        body = clean(item.get("body", ""))
        out.append((nid, app, title, body))
    return out


def confirm(question):
    return menu("Z  /  CONFIRM", ["     Cancel", "     " + question]) == 1


def detail(item):
    nid, app, title, body = item
    lines = ["     Back"]
    if nid.isdecimal():
        lines += ["     Show again", "     Delete this notification"]
    first = len(lines)
    for block in (app, title, body):
        lines += ["  " + s for s in textwrap.wrap(block, 46)]
    pick = menu("  Details", lines)
    if not pick or pick >= first:
        return
    if pick == 2 and not confirm("Delete this notification?"):
        return
    check(item in history(), "History changed. Open the center again.")
    ctl("history-pop" if pick == 1 else "history-rm", nid)


def center():
    while True:
        items = history()
        quiet = paused()
        waiting = ctl("count", "waiting")
        status = "On" if quiet else "Off"
        rows = [
            f"  {'' if quiet else ''}   Do Not Disturb   ·   {status}     {waiting} queued",
            "     Refresh",
        ]
        if items:
            rows.append("     Clear history")
        start = len(rows)
        for nid, app, title, body in items:
            rows.append(
                "     "
                + app[:20]
                + "   ·   "
                + (title or body or "Notification")[:120]
                + ("   —   " + body[:100] if title and body else "")
            )
        if not items:
            rows.append("     No closed notifications yet")
        pick = menu("  History  " + str(len(items)), rows, start if items else 1)
        if pick is None:
            return
        if pick == 0:
            ctl("set-paused", "toggle")
        elif pick == 1:
            continue
        elif not items:
            return
        elif pick == 2:
            if confirm("Clear all saved notifications?"):
                check(history() == items, "History changed. Please try again.")
                ctl("history-clear")
        else:
            detail(items[pick - start])


if __name__ == "__main__":
    try:
        center()
    except (OSError, ValueError, RuntimeError, sp.SubprocessError) as e:
        print(e, file=sys.stderr)
        if shutil.which("rofi"):
            sp.run(["rofi", "-e", html.escape(str(e)), "-theme", THEME])
        sys.exit(1)
