#!/usr/bin/python3
"""zdwm displays panel."""

import fcntl
import json
import os
import re
import select
import shutil
import signal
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


def note(msg):
    print(msg, flush=True)
    if shutil.which("notify-send"):
        try:
            sp.run(["notify-send", "-a", "Emerald", "Emerald Displays", msg], timeout=2)
        except (OSError, sp.SubprocessError):
            pass


def xr(args):
    r = sp.run(
        ["xrandr", *args],
        env=dict(os.environ, LC_ALL="C"),
        capture_output=True,
        text=True,
        timeout=5,
    )
    check(r.returncode == 0, r.stderr.strip()[:350] or "XRandR failed")
    return r.stdout


def parse(text):
    devices = {}
    item = None
    for line in text.splitlines():
        if not line:
            continue
        if not line[0].isspace():
            item = None
            m = re.match(r"([\w.-]+) connected\b(.*)", line)
            if not m:
                continue
            name, info = m.groups()
            info = info.split("(")[0].strip()
            geo = re.search(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", info)
            item = devices[name] = dict(
                primary="primary" in info.split(),
                active=bool(geo),
                pos=None,
                current=None,
                preferred=None,
                modes={},
                rotation="normal",
            )
            if geo:
                item["rotation"] = info[geo.end() :].strip() or "normal"
                check(
                    item["rotation"] in ("normal", "left", "right", "inverted"),
                    "Reflected display is unsupported",
                )
                item["pos"] = tuple(map(int, geo.groups()[2:]))
                item["size"] = tuple(map(int, geo.groups()[:2]))
            continue
        if item is None:
            continue
        m = re.match(r"\s+(\d+x\d+)\s+(.+)", line)
        if not m:
            continue
        for bit in m[2].split():
            rate = bit.rstrip("*+")
            if not re.fullmatch(r"\d+(?:\.\d+)?", rate):
                continue
            modes = item["modes"].setdefault(m[1], [])
            if rate not in modes:
                modes.append(rate)
            if "*" in bit:
                item["current"] = (m[1], rate)
            if "+" in bit and not item["preferred"]:
                item["preferred"] = (m[1], rate)
    check(devices and any(d["active"] for d in devices.values()), "No active X11 display detected")
    for name, d in devices.items():
        if d["active"]:
            check(
                d["current"] and dimensions(d, d["current"][0]) == d["size"],
                "Unsupported current mode on " + name,
            )
    return devices


def size(m):
    return tuple(map(int, m.split("x")))


def dimensions(d, mode):
    w, h = size(mode)
    return (h, w) if d["rotation"] in ("left", "right") else (w, h)


def snapshot(dev):
    return {k: (*d["current"], *d["pos"]) for k, d in dev.items() if d["active"]}


def primary(dev):
    return next((k for k, d in dev.items() if d["primary"]), None)


def cmd(dev, plan, main):
    check(plan and (main is None or main in plan), "Invalid primary or empty layout")
    args = [] if main else ["--noprimary"]
    for k, d in dev.items():
        if k not in plan:
            args += ["--output", k, "--off"]
            continue
        mode, rate, x, y = plan[k]
        check(rate in d["modes"].get(mode, []), "Unsupported mode on " + k)
        args += ["--output", k, "--mode", mode, "--rotate", d["rotation"], "--pos", f"{x}x{y}"]
        if float(rate) > 0:
            args += ["--rate", rate]
        if k == main:
            args += ["--primary"]
    return args


def best(d, mode=None):
    if mode is None:
        opt = d["preferred"] or d["current"]
        if opt:
            return opt
        mode = next(iter(d["modes"]), None)
    check(mode in d["modes"], "Display did not report a usable resolution")
    for opt in [d["current"], d["preferred"]]:
        if opt and opt[0] == mode:
            return opt
    return mode, d["modes"][mode][0]


def pair(dev, a, b, layout):
    if layout == "Mirror":
        common = set(dev[a]["modes"]) & set(dev[b]["modes"])
        check(common, "No common resolution for mirroring")
        mode = max(common, key=lambda m: size(m)[0] * size(m)[1])
        return {k: (*best(dev[k], mode), 0, 0) for k in (a, b)}
    ma = dev[a]["current"] or best(dev[a])
    mb = dev[b]["current"] or best(dev[b])
    wa, ha = dimensions(dev[a], ma[0])
    wb, hb = dimensions(dev[b], mb[0])
    return {
        a: (*ma, wb if layout == "Left" else 0, hb if layout == "Above" else 0),
        b: (*mb, wa if layout == "Right" else 0, ha if layout == "Below" else 0),
    }


def resize(dev, k, mode, rate):
    old = snapshot(dev)
    _, _, x, y = old[k]
    w, h = dimensions(dev[k], mode)
    ow, oh = dev[k]["size"]
    for other, (m, r, u, v) in list(old.items()):
        if k == other:
            continue
        if (x, y) == (u, v) and m != mode:
            old[other] = (*best(dev[other], mode), u, v)
        else:
            old[other] = (
                m,
                r,
                u + (w - ow if u >= x + ow else 0),
                v + (h - oh if v >= y + oh else 0),
            )
    old[k] = (mode, rate, x, y)
    return old


def menu(title, items, timeout=None):
    style = 'window { width: calc(69ch min 94%); location: center; anchor: center; } listview { columns: 1; lines: 9; fixed-height: false; } entry { placeholder: "Search…"; }'
    try:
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
                "-theme",
                THEME,
                "-theme-str",
                style,
                "-p",
                title,
            ],
            input="\n".join("  " + label for label, value in items) + "\n",
            text=True,
            stdout=sp.PIPE,
            timeout=timeout,
        )
    except sp.TimeoutExpired:
        return None
    if p.returncode == 1:
        return None
    check(p.returncode == 0 and p.stdout.strip().isdigit(), "Rofi failed")
    return items[int(p.stdout)][1]


def fresh():
    return parse(xr(["--query"]))


def rollback(args):
    try:
        xr(args)
        note("Previous display layout restored.")
    except (RuntimeError, OSError, sp.SubprocessError):
        try:
            names = re.findall(r"(?m)^([\w.-]+) connected\b", xr(["--query"]))
            k = next((n for n in names if internal(n)), next(iter(names), None))
            check(k, "No display connected")
            xr(["--output", k, "--auto", "--primary"])
            note("Could not restore exact layout. Enabled " + k)
        except Exception as e:
            note("Restore failed: " + str(e))


def guard(fd, old):
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    if select.select([fd], [], [], 22)[0] and os.read(fd, 1) == b"Y":
        return
    rollback(old)


def apply(dev, plan, main, preview, rotation=None):
    proposed = {k: v.copy() for k, v in dev.items()}
    if rotation:
        proposed[rotation[0]]["rotation"] = rotation[1]
    args = cmd(proposed, plan, main)
    old = cmd(dev, snapshot(dev), primary(dev))
    check(fresh() == dev, "Displays changed. Reopen the menu.")
    if preview:
        print("Preview only: xrandr", " ".join(args))
        menu(
            "Preview only",
            [(f"{k}   {v[0]}   {v[1]} Hz   +{v[2]} +{v[3]}", None) for k, v in plan.items()]
            + [("Close without applying", None)],
        )
        return
    if old == args:
        note("Already using this layout.")
        return
    xr(["--dryrun", *args])
    rd, wr = os.pipe()
    try:
        watcher = sp.Popen(
            [sys.executable, str(SELF), "--watch", str(rd), json.dumps(old)],
            pass_fds=(rd,),
            start_new_session=True,
        )
    except BaseException:
        os.close(wr)
        raise
    finally:
        os.close(rd)
    try:
        xr(args)
        ok = menu(
            "Keep changes?  15s",
            [("↶   Restore previous layout", False), ("✓   Keep changes", True)],
            15,
        )
        if ok and watcher.poll() is None:
            os.write(wr, b"Y")
    finally:
        os.close(wr)
        watcher.wait()


def internal(k):
    return k.lower().startswith(("edp", "lvds", "dsi"))


def panel(preview):
    while True:
        dev = fresh()
        active = snapshot(dev)
        main = primary(dev)
        items = []
        for k, d in dev.items():
            text = "   ".join(d["current"]) + " Hz" if k in active else "Off"
            label = ("Laptop  ·  " if internal(k) else "") + k
            items.append((("★  " if k == main else "  ") + label + "    " + text, k))
        pick = menu("Displays" if not preview else "Preview", items + [("↻  Refresh outputs", "")])
        if pick is None:
            return
        if not pick:
            continue
        options = []
        if pick in active:
            options += [
                ("Resolution & refresh rate", "mode"),
                ("Make primary", "primary"),
                ("Rotation", "rotation"),
            ]
        if len(dev) > 1:
            options.append(("Use only " + pick, "only"))
            if len(dev) == 2:
                other = next(k for k in dev if k != pick)
                options += (
                    [(pick + "   " + op.lower() + " of   " + other, op) for op in ["Right", "Left"]]
                    + [(pick + "   " + op.lower() + "   " + other, op) for op in ["Above", "Below"]]
                    + [("Mirror both displays", "Mirror")]
                )
        options.append(("Use preferred mode", "preferred"))
        option = menu(pick, options + [("Back", None)])
        if not option:
            continue
        if option == "rotation":
            rotate = menu(
                "Rotation", [(s.title(), s) for s in ("normal", "left", "right", "inverted")]
            )
            if not rotate:
                continue
            proposed = {k: v.copy() for k, v in dev.items()}
            proposed[pick]["rotation"] = rotate
            plan = resize(proposed, pick, *dev[pick]["current"])
            apply(dev, plan, main, preview, (pick, rotate))
            return
        if option == "primary":
            plan = active
            main = pick
        elif option == "only":
            plan = {pick: (*best(dev[pick]), 0, 0)}
            main = pick
        elif option in ("mode", "preferred"):
            if option == "mode":
                mode = menu(
                    "Resolution",
                    [
                        (("✓  " if dev[pick]["current"][0] == m else "") + m, m)
                        for m in dev[pick]["modes"]
                    ],
                )
                if not mode:
                    continue
                rate = menu(
                    "Refresh",
                    [
                        (("✓  " if dev[pick]["current"] == (mode, r) else "") + r + " Hz", r)
                        for r in dev[pick]["modes"][mode]
                    ],
                )
                if not rate:
                    continue
            else:
                mode, rate = best(dev[pick])
            if pick in active:
                plan = resize(dev, pick, mode, rate)
            else:
                plan = active.copy()
                plan[pick] = (mode, rate, max(v[2] + size(v[0])[0] for v in active.values()), 0)
        else:
            plan = pair(dev, other, pick, option)
            if main not in plan:
                main = other
        apply(dev, plan, main, preview)
        return


if __name__ == "__main__":
    try:
        args = sys.argv[1:]
        if len(args) == 3 and args[0] == "--watch":
            guard(int(args[1]), json.loads(args[2]))
        else:
            check(
                os.environ.get("XDG_SESSION_TYPE") == "x11"
                and os.getenv("XDG_CURRENT_DESKTOP") == "dwm",
                "Open from dwm X11",
            )
            check(
                THEME.is_file() and shutil.which("xrandr") and shutil.which("rofi"),
                "Missing Emerald theme, xrandr or rofi",
            )
            if args not in ([], ["--preview"]):
                sys.exit("Use --preview or no options")
            with (Path(os.environ["XDG_RUNTIME_DIR"]) / "emerald-displays.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                panel(bool(args))
    except (OSError, RuntimeError, sp.SubprocessError, KeyError) as exc:
        note(str(exc))
        sys.exit(1)
