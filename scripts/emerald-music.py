#!/usr/bin/python3
"""zdwm music panel."""

import os
import re
import shutil
import subprocess as sp
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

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
PIN = STATE / "music-player"


def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def ctl(*args, strict=False):
    p = sp.run(
        ["playerctl", *args],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=2,
        env=dict(os.environ, LC_NUMERIC="C"),
    )
    if strict:
        check(p.returncode == 0, p.stderr.strip() or "This player does not support that action.")
    return p.stdout.strip() if p.returncode == 0 else ""


def players():
    raw = ctl("-a", "-f", "{{playerInstance}} {{status}}", "status")
    pairs = {}
    for line in raw.splitlines():
        k, _, s = line.partition(" ")
        if s in ("Playing", "Paused", "Stopped") and re.fullmatch("[a-zA-Z0-9_.-]+", k):
            pairs[k] = s
    if not pairs:
        for k in ctl("-l").splitlines():
            if re.fullmatch("[a-zA-Z0-9_.-]+", k):
                pairs[k] = ctl("-p", k, "status") or "Stopped"
    return pairs


def select(pairs):
    pin = PIN.read_text().strip() if PIN.is_file() else ""
    if pin in pairs:
        return pin
    return next((p for p in pairs if pairs[p] == "Playing"), next(iter(pairs), ""))


def clean(s, n=42):
    t = " ".join("".join(x if x.isprintable() else " " for x in s).split())
    return t[: n - 1] + "…" if len(t) > n else t


def stamp(n):
    return "%d:%02d" % divmod(max(0, int(n)), 60)


def number(s):
    try:
        return max(0, min(float(s), 1e15))
    except ValueError:
        return 0


def menu(title, rows, cover="", idx=0):
    style = (
        "window { location: northeast; anchor: northeast; x-offset: -12px; y-offset: 40px; width: calc(58ch min 94%); } "
        "listview { columns: 1; lines: " + str(min(len(rows), 9)) + "; fixed-height: false; } "
        'entry { placeholder: "Search…"; } element-text { vertical-align: 0.5; } element-icon { size: 32px; }'
    )
    items = list(rows)
    if cover:
        items[0] += "\0icon\x1f" + cover
    p = sp.run(
        [
            "rofi",
            "-dmenu",
            "-i",
            "-no-custom",
            "-no-auto-select",
            "-no-markup-rows",
            "-show-icons",
            "-format",
            "i",
            "-selected-row",
            str(idx),
            "-p",
            title,
            "-theme",
            THEME,
            "-theme-str",
            style,
        ],
        input="\n".join(items) + "\n",
        text=True,
        stdout=sp.PIPE,
    )
    if p.returncode == 1:
        return None
    check(p.returncode == 0 and p.stdout.strip().isdigit(), "Could not open Rofi")
    i = int(p.stdout)
    return i if i < len(items) else None


def artwork(url):
    try:
        u = urlsplit(url)
        if u.scheme != "file" or u.netloc not in ("", "localhost"):
            return ""
        p = Path(unquote(u.path))
        if (
            p.is_absolute()
            and str(p).isprintable()
            and p.suffix.lower() in (".jpg", ".png", ".jpeg", ".webp")
            and p.is_file()
            and p.stat().st_size < 12000000
        ):
            return str(p)
    except (ValueError, OSError):
        pass
    return ""


def center(button=1, demo=False):
    idx = 3
    while True:
        ps = {"Emerald • Preview": "Playing"} if demo else players()
        k = select(ps)
        if not k:
            if (
                button == 1
                and menu(
                    "  Music",
                    ["   Refresh players", "   Start playback in Firefox or a music app"],
                )
                == 0
            ):
                continue
            return
        if button != 1:
            if button in (3, 4, 5):
                ctl("-p", k, {3: "play-pause", 4: "previous", 5: "next"}[button], strict=True)
            return

        def meta(field, player=k):
            return ctl("-p", player, "metadata", field)

        if demo:
            title, artist, pos, total, cover = "Emerald Midnight", "zdwm", 94, 228, ""
        else:
            title = clean(meta("xesam:title")) or clean(k)
            artist = clean(meta("xesam:artist")) or clean(k)
            pos = number(ctl("-p", k, "position"))
            total = number(meta("mpris:length")) / 1e6
            cover = artwork(meta("mpris:artUrl"))
        filled = round(16 * min(1, pos / total)) if total else 0
        line = (
            stamp(pos)
            + "   "
            + (
                "━" * filled + "─" * (16 - filled) + "   " + stamp(total)
                if total
                else "•  " + ps[k]
            )
        )
        rows = [
            "   " + title,
            "   " + artist,
            "    " + line,
            "   Pause" if ps[k] == "Playing" else "   Play",
            "   Previous",
            "   Next",
            "   Back 10 seconds",
            "   Forward 10 seconds",
            "   Player  ·  " + clean(k, 27),
        ]
        i = menu("  Now playing", rows, cover, idx)
        if i is None or demo:
            return
        if i == 8:
            names = list(ps)
            pick = menu(
                "  Players",
                ["Auto  ·  Prefer playing"] + [clean(name) + "  ·  " + ps[name] for name in names],
            )
            if pick is not None:
                STATE.mkdir(parents=True, exist_ok=True)
                if pick:
                    PIN.write_text(names[pick - 1])
                else:
                    PIN.unlink(missing_ok=True)
            idx = 3
        elif i >= 3:
            cmd = [
                ("play-pause",),
                ("previous",),
                ("next",),
                ("position", "10-"),
                ("position", "10+"),
            ][i - 3]
            ctl("-p", k, *cmd, strict=True)
            idx = i
            time.sleep(0.14)


if __name__ == "__main__":
    a = sys.argv[1:]
    try:
        if a == ["--preview"]:
            center(demo=True)
        elif a[:1] == ["--button"] and len(a) == 2:
            center(int(a[1]))
        elif not a:
            center()
        else:
            sys.exit("Use --preview or no arguments")
    except (RuntimeError, ValueError, OSError, sp.SubprocessError) as e:
        print(e, file=sys.stderr)
        if (not a or a[0] == "--button") and shutil.which("notify-send"):
            sp.run(["notify-send", "-a", "Emerald", "Emerald Music", str(e)[:160]])
        sys.exit(1)
