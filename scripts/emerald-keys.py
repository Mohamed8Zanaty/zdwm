#!/usr/bin/env python3
"""Searchable, low-dependency fallback for legacy sessions."""

# ruff: noqa: E402 -- import the selected installation after setting sys.path
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from zdwm.bindings import entries
from zdwm.model import load

cfg = load()
labels = {
    "Terminal": "Terminal · " + cfg["terminal"],
    "File manager": "Files · " + ("Yazi" if cfg["files"] == "zdwm-files" else cfg["files"]),
}
rows = [
    f"{key or 'Disabled':32} {group:15} {labels.get(name, name)}"
    for group, name, key in entries(cfg)
    if name not in ("Control Center", "Toggle fullscreen")
    or os.getenv("ZDWM_GEN")
    or "--list" in sys.argv
]
if "--list" in sys.argv:
    print("\n".join(rows))
else:
    theme = (
        Path(os.environ["ZDWM_GEN"]) / "launcher.rasi"
        if "ZDWM_GEN" in os.environ
        else root / "config/rofi/emerald.rasi"
    )
    subprocess.run(
        [
            "rofi",
            "-dmenu",
            "-i",
            "-no-custom",
            "-no-markup-rows",
            "-p",
            "Shortcuts",
            "-theme",
            theme,
            "-theme-str",
            "window { width: calc(90ch min 94%); }",
        ],
        input="\n".join(rows),
        text=True,
        stdout=subprocess.DEVNULL,
    )
