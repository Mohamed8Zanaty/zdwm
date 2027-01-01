"""Zathura uses its own UI and file monitor. Only F8 starts the editor."""

import os
import re
import shutil
import subprocess
from pathlib import Path

from .model import require

ENTRY = "org.pwmt.zathura.desktop"
INCLUDE = "include ../zdwm/generated/zathurarc"
MIMES = (
    "application/pdf",
    "application/x-pdf",
    "application/acrobat",
    "application/nappdf",
    "image/pdf",
)
BACKENDS = ("zathura-pdf-mupdf", "zathura-pdf-poppler")


def backend_packages():
    if shutil.which("zathura"):
        result = subprocess.run(["zathura", "--version"], capture_output=True, text=True)
        plugins = set(re.findall(r"\(plugin\) pdf-(mupdf|poppler) ", result.stdout + result.stderr))
        require(len(plugins) <= 1, "Select only one Zathura PDF plugin")
        if plugins and not result.returncode:
            return set()
    for name in BACKENDS:
        if not subprocess.call(
            ["xbps-query", "-p", "pkgver", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ):
            raise ValueError("Installed Zathura PDF plugin did not load. Check zathura --version.")
    for name in BACKENDS:
        if not subprocess.call(
            ["xbps-query", "-R", "-p", "pkgver", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ):
            return {name}
    raise ValueError("No Zathura PDF backend in the configured XBPS repositories")


def associations(text, desktop):
    # The Void desktop entry may omit PDF from MimeType. Register it explicitly.
    if not desktop:
        return text
    for section in ("Default Applications", "Added Associations"):
        header = f"[{section}]"
        if header not in text.splitlines():
            text = text.rstrip() + "\n" + header + "\n"
        match = re.search(r"(?ms)^" + re.escape(header) + r"\n(.*?)(?=^\[|\Z)", text)
        require(match, "Invalid MIME section")
        body = match[1]
        for mime in MIMES:
            pattern = r"(?m)^" + re.escape(mime) + r"[ \t]*=(.*)$"
            old = re.search(pattern, body)
            keep = [] if not old else [x for x in old[1].split(";") if x and x != desktop]
            line = mime + "=" + ";".join([desktop, *keep]) + ";"
            if old:
                body = re.sub(pattern, lambda _, value=line: value, body)
            else:
                body = line + "\n" + body
        text = text[: match.start(1)] + body + text[match.end(1) :]
    return text


def configure(text):
    return text if INCLUDE in text.splitlines() else INCLUDE + "\n" + text


def render(c, p, dark):
    roles = {
        "default": ("background", "text"),
        "statusbar": ("surface", "muted"),
        "inputbar": ("elevated", "text"),
        "completion": ("surface", "text"),
        "completion-group": ("elevated", "secondary"),
        "completion-highlight": ("primary", "on_accent"),
        "index": ("surface", "text"),
        "index-active": ("selection", "text"),
        "notification": ("surface", "info"),
        "notification-error": ("surface", "error"),
        "notification-warning": ("surface", "warning"),
        "render-loading": ("background", "muted"),
    }
    settings = {
        f"{name}-{part}": p[role]
        for name, pair in roles.items()
        for part, role in zip(("bg", "fg"), pair)
    }
    settings.update(
        {
            "font": f'"{c["mono"]}, {c["arabic_font"]} {c["font_size"]}"',
            "highlight-color": p["warning"] + "80",
            "highlight-active-color": p["primary"] + "99",
            "highlight-fg": p["on_accent"],
            "visual-caret-color": p["focus"],
            "recolor-lightcolor": dark["background"],
            "recolor-darkcolor": dark["text"],
            "recolor-keephue": True,
            "recolor-reverse-video": True,
            "recolor": c["pdf_dark"],
            "scroll-step": c["pdf_scroll"],
            "scroll-hstep": c["pdf_scroll"],
            "adjust-open": "width" if c["pdf_zoom"] == "Fit width" else "best-fit",
            "open-first-page": not c["pdf_remember"],
            "database": "sqlite",
            "pages-per-row": 2 if c["pdf_layout"] == "Facing pages" else 1,
            "single-page-mode": c["pdf_layout"] == "Single page",
            "page-cache-size": 6,
            "page-v-padding": 8,
            "page-h-padding": 8,
            "zoom-step": 10,
            "statusbar-basename": True,
            "statusbar-h-padding": 8,
            "statusbar-v-padding": 3,
            "selection-clipboard": "clipboard",
            "selection-notification": False,
            "filemonitor": "glib",
            "dbus-service": True,
            "incremental-search": True,
        }
    )

    def value(v):
        if isinstance(v, bool):
            return str(v).lower()
        return f'"{v}"' if str(v).startswith("#") else v

    lines = [f"set {k} {value(v)}" for k, v in settings.items()]
    lines += [f'map {mode}<F8> exec "zdwm-pdf-annotate $DBUS"' for mode in ("", "[fullscreen] ")]
    return "\n".join(lines) + "\n"


def reload_readers(config, previous):
    if not os.getenv("DBUS_SESSION_BUS_ADDRESS"):
        return
    # SourceConfig reapplies page layout and can move the viewport. Limit live
    # changes to generated palette values, leaving the reader's view alone.
    from .model import CONFIG

    if CONFIG.parent != Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"):
        return
    local = (CONFIG.parent / "zathura/zathurarc").read_text()
    overrides = set(re.findall(r"(?m)^\s*set\s+(\S+)", local))
    changed = [
        line
        for line in config.splitlines()
        if line not in previous.splitlines()
        and re.fullmatch(r'set [a-z-]+ "#[A-Fa-f0-9]{6,8}"', line)
        and line.split()[1] not in overrides
    ]
    if not changed:
        return

    from gi.repository import Gio, GLib

    def call(name, path, interface, method, args=None):
        return bus.call_sync(
            name, path, interface, method, args, None, Gio.DBusCallFlags.NO_AUTO_START, 800, None
        ).unpack()[0]

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        names = call(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames"
        )
    except GLib.Error:
        return
    for name in names:
        if not re.fullmatch(r"org\.pwmt\.zathura\.PID-\d+", name):
            continue
        try:
            proc = Path("/proc") / name.split("-")[-1]
            env = (proc / "environ").read_bytes().split(b"\0")
            if any(
                os.fsencode(key + "=" + os.getenv(key, "")) not in env
                for key in ("HOME", "DISPLAY", "XDG_CONFIG_HOME")
                if os.getenv(key)
            ):
                continue
            args = (proc / "cmdline").read_bytes().split(b"\0")
            if b"-c" in args or any(arg.startswith(b"--config-dir") for arg in args):
                continue
            for line in changed:
                if not call(
                    name,
                    "/org/pwmt/zathura",
                    "org.pwmt.zathura",
                    "ExecuteCommand",
                    GLib.Variant("(s)", (line,)),
                ):
                    break
        except (GLib.Error, OSError):
            # Older readers can use :source or pick up the palette on next launch.
            continue
