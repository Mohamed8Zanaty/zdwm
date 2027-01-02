#!/usr/bin/python3
import calendar
import ctypes as ct
import datetime
import json
import os
import re
import shutil
import subprocess as sp
import sys
import time
from html import escape
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zdwm import audio as mixer  # noqa: E402
from zdwm.typography import terminal_options  # noqa: E402

D = Path(__file__).resolve().parent
R = D.parent
GEN = Path(os.getenv("ZDWM_GEN", R / "config"))
STATE = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state") / (
    "zdwm" if "ZDWM_GEN" in os.environ else "zanaty-dwm"
)


def settings():
    return json.loads((GEN / "status.json").read_text()) if "ZDWM_GEN" in os.environ else {}


THEME = GEN / "launcher.rasi" if "ZDWM_GEN" in os.environ else R / "config/rofi/emerald.rasi"
env = dict(os.environ, LC_ALL="C.UTF-8", LANGUAGE="C")


def run(*a):
    try:
        p = sp.run(a, env=env, stdout=sp.PIPE, stderr=sp.DEVNULL, timeout=1.5)
        if not p.returncode:
            return p.stdout.decode(errors="replace").strip()
    except (OSError, sp.TimeoutExpired):
        pass
    return ""


def read(p, default=""):
    try:
        return Path(p).read_text().strip()
    except OSError:
        return default


def num(p):
    try:
        return int(read(p))
    except ValueError:
        return -1


def notify(title, s):
    if shutil.which("notify-send"):
        sp.run(["notify-send", "-a", "Emerald", title, escape(s)])
    else:
        print(s, flush=True)


def launch(*args):
    os.execvp(str(args[0]), [str(a) for a in args])


def term(*args):
    launch("kitty", *terminal_options(settings()), *args)


def menu(title, items, style=""):
    p = sp.run(
        [
            "rofi",
            "-dmenu",
            "-i",
            "-no-custom",
            "-no-markup-rows",
            "-format",
            "i",
            "-p",
            title,
            "-theme",
            THEME,
            "-theme-str",
            "listview { columns: 1; lines: 9; fixed-height: false; } " + style,
        ],
        input="\n".join(items) + "\n",
        stdout=sp.PIPE,
        text=True,
    )
    if p.returncode == 0 and p.stdout.strip().isdigit():
        return int(p.stdout)


def keyboard(toggle=False):
    x = ct.CDLL("libX11.so.6")
    x.XOpenDisplay.restype = ct.c_void_p
    d = ct.c_void_p(x.XOpenDisplay(None))
    if not d:
        return "?"
    try:
        state = (ct.c_ubyte * 64)()
        if x.XkbGetState(d, 256, ct.byref(state)) != 0:
            return "?"
        g = state[0] % 2
        if toggle and "," in settings().get("keyboard", "us,eg"):
            x.XkbLockGroup(d, 256, 1 - g)
        return ("EN", "AR")[g]
    finally:
        x.XCloseDisplay(d)


def memory():
    d = {
        s.split(":")[0]: int(s.split()[1])
        for s in read("/proc/meminfo").splitlines()
        if s.startswith(("MemAvailable:", "MemTotal:"))
    }
    total = d["MemTotal"] / 1048576
    return total - d["MemAvailable"] / 1048576, total


def cpu():
    a = list(map(int, read("/proc/stat").splitlines()[0].split()[1:9]))
    return sum(a), sum(a[3:5])


def temp():
    for name in Path("/sys/class/hwmon").glob("hwmon*/name"):
        if read(name) == "coretemp":
            v = num(name.parent / "temp1_input")
            if v > 0:
                return v // 1000
    return None


def supply():
    b = next(Path("/sys/class/power_supply").glob("BAT*"), Path("/nonexistent"))
    return num(b / "capacity"), read(b / "status", "No battery")


def basic_battery():
    b, st = supply()
    return (
        "8 AC"
        if b < 0
        else ("0" if st == "Charging" or b > 30 else "7" if b <= 15 else "5")
        + (
            " "
            if st == "Charging"
            else " "
            if b >= 80
            else " "
            if b >= 55
            else " "
            if b >= 30
            else " "
            if b > 10
            else " "
        )
        + str(b)
        + "%"
    )


def light():
    b = next(Path("/sys/class/backlight").glob("*"), Path("/nonexistent"))
    top = num(b / "max_brightness")
    return round(100 * num(b / "brightness") / top) if top > 0 else -1


def wifi():
    s = run(
        "nmcli",
        "-c",
        "no",
        "-t",
        "-e",
        "no",
        "-f",
        "IN-USE,SSID",
        "device",
        "wifi",
        "list",
        "--rescan",
        "no",
    )
    name = next((line[2:] for line in s.splitlines() if line.startswith("*:")), "")
    name = "".join(c for c in name if c.isprintable() and c != "|")
    return name[:12] + ("…" if len(name) > 12 else "")


def bluetooth():
    try:
        from gi.repository import Gio

        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        data = bus.call_sync(
            "org.bluez",
            "/",
            "org.freedesktop.DBus.ObjectManager",
            "GetManagedObjects",
            None,
            None,
            0,
            600,
            None,
        ).unpack()[0]
        if any(x.get("org.bluez.Device1", {}).get("Connected") for x in data.values()):
            return "4 •"
        if any(x.get("org.bluez.Adapter1", {}).get("Powered") for x in data.values()):
            return "4"
    except Exception:
        pass
    return "8"


def emerald_bell():
    # Read pause state and counts together instead of starting two shell pipelines.
    try:
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        props = bus.call_sync(
            "org.freedesktop.Notifications",
            "/org/freedesktop/Notifications",
            "org.freedesktop.DBus.Properties",
            "GetAll",
            GLib.Variant("(s)", ("org.dunstproject.cmd0",)),
            GLib.VariantType.new("(a{sv})"),
            Gio.DBusCallFlags.NO_AUTO_START,
            600,
            None,
        ).unpack()[0]
        quiet = props["paused"]
        n = props["waitingLength" if quiet else "historyLength"]
        if type(quiet) is not bool or type(n) is not int or n < 0:
            raise ValueError("Unexpected Dunst properties")
    except Exception:
        pause = run("dunstctl", "is-paused").lower()
        if pause not in ("true", "false"):
            return "8 ?"
        quiet = pause == "true"
        v = run("dunstctl", "count", "waiting" if quiet else "history")
        n = int(v) if v.isdecimal() else 0
    return ("5" if quiet else ("0" if n else "8")) + (
        " " + str(n) if 0 < n < 100 else " 99+" if n else ""
    )


def emerald_music_block():
    try:
        states = run("playerctl", "-a", "-f", "{{playerInstance}} {{status}}", "status")
        pairs = dict(row.rsplit(" ", 1) for row in states.splitlines() if " " in row)
        pin = read(STATE / "music-player")
        active = pairs.get(pin) or (
            "Playing" if "Playing" in pairs.values() else next(iter(pairs.values()), "")
        )
        if active == "Playing":
            return "0"
        if active == "Paused":
            return "5"
    except Exception:
        pass
    return "8"


def status():
    import signal

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    # Take the same per-screen selection as zdwmd before starting any monitors.
    x = ct.CDLL("libX11.so.6")
    display, xid = ct.c_void_p, ct.c_ulong
    x.XOpenDisplay.restype = display
    d = display(x.XOpenDisplay(None))
    if not d:
        return
    try:
        x.XDefaultRootWindow.argtypes = (display,)
        x.XDefaultRootWindow.restype = xid
        x.XInternAtom.argtypes = (display, ct.c_char_p, ct.c_int)
        x.XInternAtom.restype = xid
        x.XGetSelectionOwner.argtypes = (display, xid)
        x.XGetSelectionOwner.restype = xid
        x.XCreateSimpleWindow.argtypes = (
            display, xid, ct.c_int, ct.c_int, ct.c_uint, ct.c_uint, ct.c_uint, xid, xid
        )
        x.XCreateSimpleWindow.restype = xid
        x.XSetSelectionOwner.argtypes = (display, xid, xid, xid)
        root = x.XDefaultRootWindow(d)
        selection = x.XInternAtom(d, f"_ZDWM_STATUS_BACKEND_{root}".encode(), 0)
        owner = x.XCreateSimpleWindow(d, root, 0, 0, 1, 1, 0, 0, 0)
        x.XGrabServer(d)
        try:
            if x.XGetSelectionOwner(d, selection):
                return
            x.XSetSelectionOwner(d, selection, owner, 0)
        finally:
            x.XUngrabServer(d)
            x.XFlush(d)
        monitor = mixer.Monitor()
        try:
            publish(monitor)
        finally:
            monitor.close()
    finally:
        x.XCloseDisplay(d)


def publish(monitor):
    import runpy

    # Avoid private-use tofu on minimal installs.
    icons = bool(run("fc-list", ":charset=f2db", "family"))
    speakers = icons and bool(run("fc-list", ":charset=f057f-f0581", "family"))
    fallback = (
        "CPU",
        "RAM",
        "Temp",
        "Wi-Fi",
        "BT",
        "Vol",
        "Light",
        "Bat",
        "",
        "Music",
        "DND",
        "",
        "Power",
    )
    try:
        battery_monitor = runpy.run_path(str(D / "emerald-battery.py"))["Monitor"]()
    except Exception as err:
        print(err, file=sys.stderr)
        battery_monitor = None
    battery_label = ""
    prev, idle = cpu()
    old = ""
    tick = 0

    def speaker():
        block = mixer.label(monitor.state, speakers)
        return block if speakers else block[0] + "Vol " + block[1:]

    while not os.getenv("ZDWM_SOCKET") or Path(os.environ["ZDWM_SOCKET"]).exists():
        cfg = settings()
        enabled = cfg.get("modules")

        def visible(key, enabled=enabled):
            return enabled is None or key in enabled

        if tick % 3 == 0:
            ssid = wifi() if visible("wifi") else ""
            bt = bluetooth() if visible("bt") else ""
        total, now = cpu()
        pct = (
            max(0, min(100, round(100 * (1 - (now - idle) / max(total - prev, 1)))))
            if total != prev
            else 0
        )
        prev, idle = total, now
        t = temp()
        if battery_monitor and tick % 4 == 0 and cfg.get("battery_alerts", True):
            try:
                battery_label = battery_monitor.block()
            except Exception as err:
                print(err, file=sys.stderr)
                battery_label = ""
        if not cfg.get("battery_alerts", True):
            battery_label = ""
        brightness = light()
        blocks = [
            f"0 {pct}%",
            f"1 {memory()[0]:.1f}G",
            ("7" if t and t >= 85 else "2") + " " + (str(t) + "°" if t else "?"),
            "3 " + ssid if ssid else "8 off",
            bt,
            "",
            "5 " + (str(brightness) + "%" if brightness >= 0 else "?"),
            battery_label or basic_battery(),
            "5" + keyboard(),
            "6 " + time.strftime(cfg.get("clock", "%a %d %b  %H:%M")),
            "7",
        ]
        if tick % 2 == 0:
            bell = emerald_bell() if visible("bell") else ""
        blocks.insert(9, bell)
        if tick % 2 == 0:
            music = emerald_music_block() if visible("music") else ""
        blocks.insert(9, music)
        if not icons:
            blocks = [
                s[:1] + (fallback[i] + " " + re.sub(r"[\ue000-\uf8ff]", "", s[1:]).strip()).strip()
                for i, s in enumerate(blocks)
            ]

        def push(blocks=blocks):
            nonlocal old
            text = "ZB1|" + "|".join(blocks)
            if text != old:
                if sp.call(["xsetroot", "-name", text]):
                    sys.exit(0)
                old = text

        enabled_audio = visible("volume")
        blocks[5] = speaker() if enabled_audio else ""
        push()
        tick += 1
        for _ in monitor.events(cfg.get("interval", 3), enabled_audio):
            blocks[5] = speaker()
            push()


def action(key, n):
    if key == "music":
        launch(sys.executable, D / "emerald-music.py", "--button", str(n))
        return
    if key == "bell":
        if n == 1:
            launch(sys.executable, D / "emerald-notifications.py")
        if n == 3:
            launch("dunstctl", "set-paused", "toggle")
        return
    if n in (4, 5) and key in ("volume", "light"):
        launch(
            "bash",
            D / "media.sh",
            ("vol" if key == "volume" else "bright") + ("-up" if n == 4 else "-down"),
        )
    if n == 3 and key == "volume":
        launch("bash", D / "media.sh", "mute")
    if n == 3 and key == "clock":
        launch("bash", D / "clipboard.sh")
    if n != 1:
        return
    if key == "cpu":
        term("btop" if shutil.which("btop") else "top")
    if key == "ram":
        used, total = memory()
        notify("Memory", f"Used  {used:.1f} / {total:.1f} GiB\nAvailable  {total - used:.1f} GiB")
    if key == "temp":
        lines = [s.strip() for s in run("sensors").splitlines() if "°C" in s]
        menu("  Sensors", lines or ["No temperature sensors"])
    if key in ("wifi", "bt"):
        launch(
            sys.executable, D / ("emerald-network.py" if key == "wifi" else "emerald-bluetooth.py")
        )
    if key == "power":
        launch(D / "power.sh")
    if key == "keys":
        keyboard(True)
    if key == "clock":
        day = datetime.date.today()
        menu(
            "  " + day.strftime("%B %Y"),
            ["  " + s for s in calendar.month(day.year, day.month).splitlines()[1:]],
            "window { width: calc(40ch max 310px min 94%); }",
        )
    if key == "battery" and n == 1:
        launch(sys.executable, D / "emerald-battery.py")
    if key in ("light", "volume"):
        audio = key == "volume"
        values = [10, 25, 40, 50, 65, 80, 90, 100]
        opt = menu(
            "  Volume" if audio else "  Brightness",
            (["Mute / Unmute"] if audio else []) + [f"  {v}%" for v in values],
            "window { width: calc(41ch max 310px min 94%); } element-text { font: @popup-button; }",
        )
        if opt is None:
            return
        if audio and opt == 0:
            launch("bash", D / "media.sh", "mute")
        val = str(values[opt - int(audio)]) + "%"
        if audio:
            mixer.change("volume", val)
        else:
            launch("brightnessctl", "-c", "backlight", "set", val)


if __name__ == "__main__":
    if sys.argv[1:] == ["--status"]:
        status()
    elif len(sys.argv) == 3:
        action(sys.argv[1], int(sys.argv[2]))
