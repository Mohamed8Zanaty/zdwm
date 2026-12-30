"""On-demand probes. No privileged actions and no polling service."""

import configparser
import os
import platform
import re
import runpy
import shlex
import shutil
import subprocess as sp
import time
from pathlib import Path

from . import VERSION, audio
from .dependencies import OPTIONAL, REQUIRED
from .model import CONFIG, DATA, HOME, ROOT, load, require
from .render import wall
from .store import consistent, digest


def probe(*args):
    try:
        r = sp.run(
            args,
            text=True,
            encoding="utf8",
            errors="replace",
            env=dict(os.environ, LC_ALL="C.UTF-8"),
            timeout=6,
            capture_output=True,
        )
        if not r.returncode:
            return r.stdout.strip()
    except (sp.SubprocessError, OSError):
        pass
    return ""


def output(*args):
    r = sp.run(args, text=True, errors="replace", timeout=45, capture_output=True)
    require(not r.returncode, r.stderr.strip() or "Command failed or no results")
    return r.stdout.strip() or "No changes"


def programs():
    seen = set()
    for directory in [
        DATA.parent,
        *map(Path, os.getenv("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")),
    ]:
        for path in sorted((directory / "applications").glob("*.desktop")):
            if path.name in seen:
                continue
            seen.add(path.name)
            cfg = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cfg.read(path)
                e = cfg["Desktop Entry"]
                if e.get("Type") != "Application" or e.getboolean("Hidden", False):
                    continue
                cmd = e.get("TryExec") or shlex.split(e.get("Exec", ""))[0]
                ok = bool(shutil.which(cmd) or e.getboolean("DBusActivatable", False))
                yield (
                    e["Name"],
                    e.get("Categories", "").split(";")[0],
                    path,
                    ok,
                    e.getboolean("NoDisplay", False),
                )
            except (KeyError, IndexError, ValueError, OSError, configparser.Error):
                yield (path.stem, "Invalid", path, False, True)


def doctor():
    issues = []
    notes = []
    for cmd, pkg in REQUIRED.items():
        if not shutil.which(cmd):
            issues.append("Missing " + pkg)
    missing = [pkg for cmd, pkg in OPTIONAL.items() if not shutil.which(cmd)]
    if missing:
        notes.append("Optional packages  ·  " + ", ".join(missing))
    try:
        c = load()
        if not consistent(c):
            issues.append("Generated settings need refresh")
        if not wall(c).is_file():
            issues.append("Wallpaper is unavailable")
        if c["picker_enabled"]:
            from .picker_config import ROUTE, portal_path

            for file in (
                DATA.parent / "xdg-desktop-portal/portals/zdwm.portal",
                DATA.parent / "dbus-1/services/org.freedesktop.impl.portal.desktop.zdwm.service",
            ):
                if not file.is_file():
                    issues.append("Missing picker registration · " + file.name)
            if not portal_path().is_file() or ROUTE not in portal_path().read_text().splitlines():
                issues.append("FileChooser route missing · run zdwm picker enable")
            notes.append("File picker · Yazi · test with zdwm picker single")
        else:
            notes.append("File picker · graphical")
    except (OSError, ValueError) as e:
        issues.append(str(e))
    for root in [CONFIG, DATA, DATA.parent / "applications", HOME / ".local/bin"]:
        for path in root.glob("*"):
            if path.is_symlink() and not path.exists():
                notes.append("Broken link  ·  " + path.name)
    for name in ("picom", "dunst", "xss-lock", "emerald-bar.py"):
        if len(probe("pgrep", "-x", "-u", str(os.getuid()), name).splitlines()) > 1:
            notes.append("Multiple instances  ·  " + name)
    for name, _, path, ok, hidden in programs():
        if not ok and not hidden:
            notes.append("Check desktop entry  ·  " + path.name)
    if not (ROOT / "dwm/dwm").is_file():
        issues.append("Missing dwm executable")
    manifest = ROOT / "manifest.json"
    if manifest.exists():
        import json

        for key, val in json.loads(manifest.read_text()).items():
            p = ROOT / key
            if not p.is_file() or digest(p.read_bytes()) != val:
                issues.append("Changed or missing  ·  " + key)
    return issues, notes


def metrics():
    bar = runpy.run_path(str(ROOT / "scripts/emerald-bar.py"))
    total, idle = bar["cpu"]()
    time.sleep(0.14)
    end, rest = bar["cpu"]()
    used, size = bar["memory"]()
    disk = shutil.disk_usage(HOME)
    battery, status = bar["supply"]()
    light = bar["light"]()
    volume = audio.volume()
    connection = probe("nmcli", "-t", "-f", "NAME,TYPE", "connection", "show", "--active")
    up = int(float(Path("/proc/uptime").read_text().split()[0])) // 60
    count = len(probe("xbps-query", "-l").splitlines())
    issues, _notes = doctor()
    data = {
        "CPU": f"{max(0, 100 * (1 - (rest - idle) / max(1, end - total))):.0f}%",
        "Memory": f"{used:.1f} / {size:.1f} GiB",
        "Disk": f"{disk.used / disk.total:.0%}",
        "Network": next(
            (s.rsplit(":", 1)[0] for s in connection.splitlines() if not s.endswith(":loopback")),
            "Offline" if connection else "Unavailable",
        ),
        "Sound": audio.label(volume, False)[1:] if volume else "Unavailable",
        "Keyboard": bar["keyboard"]() if os.environ.get("DISPLAY") else "No X11",
        "Uptime": f"{up // 60} h {up % 60} min",
        "Packages": str(count or "Unavailable"),
        "Health": f"{len(issues)} issues" if issues else "Checks passed",
    }
    if battery >= 0:
        data["Battery"] = f"{battery}% · {status}"
    if light >= 0:
        data["Brightness"] = f"{light}%"
    return data


def info():
    cpu = next(
        (
            s.split(":", 1)[1].strip()
            for s in Path("/proc/cpuinfo").read_text().splitlines()
            if s.startswith("model name")
        ),
        platform.machine(),
    )
    gpu = "\n".join(
        s
        for s in probe("lspci").splitlines()
        if re.search("VGA|3D controller|Display controller", s)
    )
    versions = [
        probe("xbps-query", "-p", "pkgver", p)
        for p in (
            "picom",
            "dunst",
            "kitty",
            "yazi",
            "pipewire",
            "python3-pyside6-widgets",
            "rofi",
            "dmenu",
        )
    ]
    return "\n".join(
        [
            platform.freedesktop_os_release()["PRETTY_NAME"] + "  ·  " + platform.release(),
            "zdwm " + VERSION + "  ·  dwm 6.8",
            cpu,
            gpu or "GPU unavailable",
            "  ·  ".join(filter(None, versions)),
            probe("free", "-h"),
            probe("df", "-hT", str(HOME)),
            probe("xrandr", "--listmonitors"),
        ]
    )


def packages(action, name):
    require(
        re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]{0,90}", name), "Enter one valid XBPS package name"
    )
    return {
        "Install": ["xbps-install", name],
        "Update": ["xbps-install", "-u", name],
        "Remove": ["xbps-remove", name],
    }[action]


def largest():
    import plistlib

    db = next(Path("/var/db/xbps").glob("pkgdb-*.plist"))
    data = plistlib.loads(db.read_bytes())
    rows = sorted(
        ((v.get("installed_size", 0), key) for key, v in data.items() if isinstance(v, dict)),
        reverse=True,
    )
    return "\n".join(f"{size / 1048576:7.1f} MiB   {name}" for size, name in rows[:25])


def on_display(name):
    marker = ("DISPLAY=" + os.getenv("DISPLAY", "")).encode()
    for pid in probe("pgrep", "-x", "-u", str(os.getuid()), name).splitlines():
        try:
            if marker in Path("/proc", pid, "environ").read_bytes().split(b"\0"):
                return True
        except OSError:
            continue
    return False


def theme_report():
    """Compare the active projections, application entry points and available live probes."""
    from . import integrations, store
    from .model import GEN
    from .render import palette, render, rgb
    from .typography import resolve

    c = load()
    rev = store.revision()
    files = render(c, rev)
    failed = []
    verified = []
    notes = [c["theme"].replace("-", " ").title()]
    fonts = resolve(c)
    family = fonts["families"][0]
    faces = []
    for role in ("title", "button", "body"):
        weight = fonts[role]["weight"]
        match = probe("fc-match", "-f", "%{family[0]} %{style[0]}", f"{family}:weight={weight}")
        faces.append(f"{role} {match or 'unavailable'}")
    notes.append(f"Popup fonts · requested {c['popup_font']} · " + ", ".join(faces))
    if not wall(c).is_file():
        failed.append("Missing wallpaper " + str(wall(c)))
    for key, expected in files.items():
        target = GEN / key
        if not target.is_file() or target.read_text() != expected:
            failed.append(f"Missing or stale · {target}")
    if (GEN / "fastfetch.enabled").is_file() != c["fastfetch"]:
        failed.append("Fastfetch startup flag differs")
    if not failed:
        verified.extend(["dwm palette", "bar", "wallpaper", "Rofi/dmenu", "lock", "OSD"])
    plan = integrations.plan(c, files)
    if not plan.files:
        verified.extend(plan.configured)
    for path in plan.files:
        failed.append(f"Application configuration differs · {path}")
    if os.getenv("ZDWM_SOCKET"):
        if rev in probe("xprop", "-root", "_ZDWM_REVISION"):
            verified.append("dwm live revision")
        else:
            failed.append("dwm has not acknowledged " + rev[:10])
        if c["gtk_theme"] and shutil.which("dump_xsettings"):
            settings = probe("dump_xsettings")
            if settings and files["xsettingsd.conf"].splitlines()[0] not in settings:
                failed.append("XSettings reports a different GTK theme")
            elif settings:
                verified.append("XSettings")
            else:
                plan.unsupported.append("XSettings inactive")
        if c["gtk_theme"] and not os.getenv("GTK_THEME"):
            wanted = "prefer-light" if sum(rgb(palette(c)["background"])) > 400 else "prefer-dark"
            scheme = probe("gsettings", "get", "org.gnome.desktop.interface", "color-scheme")
            if scheme.strip("'") == wanted:
                verified.append("OS " + wanted)
            elif scheme:
                plan.unsupported.append("OS preference is " + scheme)
            else:
                plan.unsupported.append("OS color scheme")
        for name in ("dunst", "picom"):
            if c[name]:
                if on_display(name):
                    verified.append(name + " running")
                else:
                    plan.unsupported.append(name + " inactive")
    else:
        notes.append("Session changes pending login")
    notes.append("Verified · " + ", ".join(verified))
    notes.append("Kitty · " + str(GEN / "kitty.conf"))
    if c["gtk_theme"] and os.getenv("GTK_THEME"):
        notes.append("Next session · inherited GTK_THEME override")
    if c["gtk_theme"]:
        notes.append("Firefox and Libadwaita · OS light/dark preference only")
    if plan.reopen:
        notes.append("Reopen · " + ", ".join(plan.reopen))
    if plan.unsupported:
        notes.append("Unavailable · " + ", ".join(plan.unsupported))
    notes.extend("Failed · " + error for error in failed)
    return failed, notes
