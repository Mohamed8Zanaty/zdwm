#!/usr/bin/python3
"""zdwm wallpaper panel."""

import json
import os
import random
import subprocess as sp
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state") / (
    "zdwm" if "ZDWM_GEN" in os.environ else "zanaty-dwm"
)
D = ROOT / "scripts"
THEME = (
    Path(os.environ["ZDWM_GEN"]) / "launcher.rasi"
    if "ZDWM_GEN" in os.environ
    else ROOT / "config/rofi/emerald.rasi"
)
SELF = Path(__file__).resolve()


def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)


WALL = ROOT / "wallpapers"
LAST = STATE / "wallpaper-name"


def files():
    return sorted(
        (
            x
            for x in WALL.iterdir()
            if x.is_file()
            and x.suffix.lower() in {".jpg", ".jpeg", ".webp", ".png", ".svg"}
            and x.name.isprintable()
        ),
        key=lambda x: x.name.casefold(),
    )


def current():
    if "ZDWM_GEN" in os.environ:
        return Path(
            json.loads((Path(os.environ["ZDWM_GEN"]) / "status.json").read_text())["wall"]
        ).name
    try:
        return LAST.read_text()
    except FileNotFoundError:
        return ""


def apply(path, save=True):
    if save and "ZDWM_GEN" in os.environ:
        return sp.run(["zdwm", "wallpaper", path], check=True)
    sp.run(["feh", "--no-fehbg", "--bg-fill", path], check=True, timeout=15)
    if save:
        STATE.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=STATE, delete=False) as f:
            f.write(path.name)
        os.replace(f.name, LAST)


def menu():
    pics = files()
    last = current()

    def row(label, icon):
        return label + "\0icon\x1f" + str(icon)

    lines = [row(("✓  " if p.name == last else "") + p.name, p) for p in pics]
    if len(pics) > 1:
        lines.append(row("Random wallpaper", "media-playlist-shuffle"))
    lines.append(row("Open wallpapers folder", "folder-pictures"))
    style = """window { location: center; anchor: center; width: calc(82ch min 94%); }
    listview { columns: 2; lines: 3; fixed-height: false; spacing: 8px; }
    element { children: [element-icon,element-text]; orientation: vertical; padding: 8px; spacing: 4px; }
    element-icon { size: 112px; horizontal-align: 0.5; }
    element-text { horizontal-align: 0.5; vertical-align: 0.5; }
    entry { placeholder: "Find a wallpaper…"; }"""
    opt = sp.run(
        [
            "rofi",
            "-dmenu",
            "-show-icons",
            "-i",
            "-no-custom",
            "-no-markup-rows",
            "-no-auto-select",
            "-format",
            "i",
            "-p",
            "  WALLS",
            "-theme",
            THEME,
            "-theme-str",
            style,
        ],
        input="\n".join(lines) + "\n",
        text=True,
        capture_output=True,
    )
    if opt.returncode == 1:
        return
    check(opt.returncode == 0 and opt.stdout.strip().isdigit(), opt.stderr or "Rofi failed")
    i = int(opt.stdout)
    check(0 <= i < len(lines), "Invalid selection")
    if i == len(lines) - 1:
        sp.Popen(["xdg-open", WALL], start_new_session=True)
        return
    path = pics[i] if i < len(pics) else random.choice([p for p in pics if p.name != last])
    apply(path)
    print("Wallpaper:", path.name)


if __name__ == "__main__":
    if sys.argv[1:] == ["--apply"]:
        image = next((p for p in files() if p.name == current()), None)
        if image is None:
            sys.exit(1)
        apply(image, False)
    else:
        menu()
