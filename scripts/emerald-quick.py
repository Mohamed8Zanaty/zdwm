#!/usr/bin/python3
"""zdwm quick panel."""

import os
import re
import runpy
import shutil
import subprocess as sp
import sys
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


def panel(title, rows, selected=0):
    style = (
        "window { location: northeast; anchor: northeast; x-offset: -12px; y-offset: 40px; width: 495px; } "
        "listview { columns: 1; lines: " + str(len(rows)) + "; fixed-height: false; } "
        'entry { placeholder: "Search…"; } element-text { vertical-align: 0.5; }'
    )
    p = sp.run(
        [
            "rofi",
            "-dmenu",
            "-i",
            "-no-custom",
            "-no-auto-select",
            "-no-markup-rows",
            "-format",
            "i",
            "-selected-row",
            str(selected),
            "-p",
            title,
            "-theme",
            THEME,
            "-theme-str",
            style,
        ],
        input="\n".join(rows) + "\n",
        text=True,
        stdout=sp.PIPE,
    )
    if p.returncode == 1:
        return None
    check(p.returncode == 0 and p.stdout.strip().isdigit(), "Could not open Rofi")
    return int(p.stdout)


def audio(bar, source=False):
    s = bar["run"](
        "wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@" if source else "@DEFAULT_AUDIO_SINK@"
    )
    if "MUTED" in s:
        return "Muted"
    m = re.search(r"Volume:\s*([0-9.]+)", s)
    if not m:
        return "Unavailable"
    return "On" if source else round(100 * float(m[1]))


def meter(n):
    if not isinstance(n, int):
        return n
    if n < 0:
        return "Unavailable"
    k = min(10, round(n / 10))
    return "━" * k + "·" * (10 - k) + f"  {n}%"


def main():
    bar = runpy.run_path(str(D / "emerald-bar.py"))
    pos = 0
    while True:
        ssid = bar["wifi"]()
        if not ssid:
            radio = bar["run"]("nmcli", "radio", "wifi")
            ssid = {"enabled": "Disconnected", "disabled": "Off"}.get(radio, "Unavailable")
        bt = bar["bluetooth"]()
        b, state = bar["supply"]()
        vol = audio(bar)
        items = [
            ("wifi", "", "Wi-Fi", ssid),
            (
                "bt",
                "",
                "Bluetooth",
                "Connected" if "•" in bt else "On" if bt.startswith("4") else "Off / unavailable",
            ),
            ("volume", "", "Volume", meter(vol)),
            ("light", "", "Brightness", meter(bar["light"]())),
            ("mic", "", "Microphone", audio(bar, True)),
            ("keys", "", "Keyboard", bar["keyboard"]() + "  ⇄"),
            ("battery", "", "Battery", f"{b}%  ·  {state}" if b >= 0 else state),
            ("lock", "", "Lock screen", "Super + Shift + L"),
            ("power", "", "Power menu", "Super + X"),
        ]
        rows = [f"  {icon}   {label:<15} {value}" for _, icon, label, value in items]
        pos = panel("Z  /  QUICK", rows, pos)
        if pos is None:
            return
        action = items[pos][0]
        if action in ("lock", "power"):
            sp.run(["bash", D / "power.sh", action if action == "lock" else "menu"], check=True)
            return
        if action == "mic":
            sp.run(["bash", D / "media.sh", "mic"], check=True)
        elif action == "keys":
            bar["keyboard"](True)
        elif action == "battery":
            bar["action"]("battery", 1)
            return
        elif action in ("volume", "light"):
            isvol = action == "volume"
            steps = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
            options = ["     Back"] + (["     Mute / Unmute"] if isvol else [])
            target = panel(
                "  Volume" if isvol else "  Brightness",
                options + ["      " + meter(n) for n in steps],
            )
            if not target:
                continue
            if target < len(options):
                sp.run(["bash", D / "media.sh", "mute"], check=True)
            else:
                val = str(steps[target - len(options)]) + "%"
                if isvol:
                    sp.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", val], check=True)
                    if vol == "Muted":
                        sp.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"], check=True)
                else:
                    sp.run(["brightnessctl", "-c", "backlight", "set", val], check=True)
        else:
            path = D / ("emerald-network.py" if action == "wifi" else "emerald-bluetooth.py")
            sp.run(["/usr/bin/python3", path], check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, sp.SubprocessError) as e:
        print(e, file=sys.stderr)
        if shutil.which("notify-send"):
            sp.run(["notify-send", "Emerald Quick Settings", str(e)])
        sys.exit(1)
