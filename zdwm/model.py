"""Typed preferences shared by the command line, renderer and Qt editor."""

import os
import re
import shlex
import tomllib
from pathlib import Path

from .bindings import ACTIONS, MAX_CUSTOM, entries, parse
from .typography import CONTROLS

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()


def xdg(key, fallback):
    path = Path(os.getenv("XDG_" + key + "_HOME", ""))
    return (path if path.is_absolute() else HOME / fallback) / "zdwm"


CONFIG = xdg("CONFIG", ".config")
STATE = xdg("STATE", ".local/state")
DATA = xdg("DATA", ".local/share")
FILE = CONFIG / "config.toml"
GEN = CONFIG / "generated"
HISTORY = STATE / "history"
PROFILES = CONFIG / "profiles"
THEMES = ["emerald-midnight", "arctic-frost", "amethyst-dream", "desert-bloom"]
LAYOUTS = ["Tile", "Floating", "Monocle"]
MODULES = "cpu ram temp wifi bt volume light battery keys music bell clock power".split()
APPS = dict(terminal="kitty", files="zdwm-files", browser="firefox", editor="codium", player="mpv")
# Values are booleans, strings, (default, min, max), or choices with default first.
PAGES = {
    "Appearance": {
        "Theme": dict(
            theme=THEMES,
            wallpaper="",
            scaling=["fill", "scale", "center", "max", "tile"],
            accent="",
            mode=["Automatic", "Dark", "Light"],
        ),
        "Typography": CONTROLS,
        "Desktop fonts & icons": dict(
            font="Noto Sans",
            font_size=(10, 8, 20),
            arabic_font="Noto Sans Arabic",
            mono="JetBrainsMono Nerd Font",
            icons="Papirus-Dark",
            cursor="Adwaita",
            cursor_size=(24, 16, 64),
            gtk_theme=True,
            qt_theme=True,
        ),
        "Effects": dict(
            corners=(12, 0, 36),
            shadows=True,
            blur=False,
            inactive_opacity=(96, 65, 100),
            fade=True,
            animate_open=True,
            animation_ms=(150, 50, 600),
            reduced_motion=False,
        ),
    },
    "Windows": {
        "Layout": dict(
            layout=LAYOUTS,
            master_percent=(55, 10, 90),
            masters=(1, 0, 9),
            inner_gap=(10, 0, 60),
            outer_gap=(10, 0, 80),
            smart_gaps=True,
            padding=(0, 0, 40),
        ),
        "Focus & placement": dict(
            border_width=(2, 0, 10),
            border_color="",
            focus_color="",
            follow_mouse=True,
            center_floating=True,
            float_new=False,
            fullscreen_lock=True,
            snap=(32, 0, 100),
            mouse_modifier=["Super", "Alt"],
            touchpad=True,
        ),
        "Workspace layouts": {f"workspace_{i}": ["Default", *LAYOUTS] for i in range(1, 10)},
    },
    "Bar & workspaces": {
        "Panel": dict(
            show_bar=True,
            position=["Top", "Bottom"],
            bar_height=(32, 24, 64),
            bar_padding=(7, 1, 18),
            bar_font="JetBrainsMono Nerd Font",
            bar_size=(11, 8, 18),
            bar_color="",
            bar_text="",
            show_title=False,
            show_layout=True,
        ),
        "Workspaces": dict(
            hide_empty=True,
            pinned="1",
            labels="1 2 3 4 5 6 7 8 9",
            indicator=["Rounded", "Underline", "Pill"],
            active_color="",
            previews=True,
        ),
        "Status": dict(clock="%a %d %b  %H:%M", interval=(3, 1, 30)),
    },
    "Keyboard": {
        "Layout & repeat": dict(
            keyboard=["us,eg", "us"],
            switch=["alt_shift_toggle", "win_space_toggle", "ctrl_shift_toggle"],
            delay=(400, 100, 1200),
            repeat=(32, 5, 80),
            caps=["Normal", "Escape", "Control", "Disabled"],
            numlock=["Unchanged", "On", "Off"],
        ),
    },
    "Applications": {
        "Preferred applications": {k: v for k, v in APPS.items() if k not in ("files", "terminal")}
    },
    "PDF Reader": {
        "Reading": dict(
            pdf_reader="Zathura",
            pdf_layout=["Continuous", "Single page", "Facing pages"],
            pdf_dark=False,
            pdf_zoom=["Fit width", "Fit page"],
            pdf_scroll=(45, 5, 200),
            pdf_remember=True,
        ),
        "Annotations": dict(
            pen_color="",
            highlight_color="",
            pen_width=(3, 1, 32),
            pdf_toolbar=True,
        ),
    },
    "File Picker": {
        "Desktop portal": dict(picker_enabled=True),
        "Floating window": dict(
            picker_width=(70, 30, 100),
            picker_height=(65, 30, 100),
            picker_center=True,
        ),
        "Navigation": dict(picker_preview=True, picker_remember=True, picker_hidden=False),
    },
    "File Manager": {
        "Default application": dict(files=["zdwm-files", "dolphin"]),
        "Directory view": dict(
            show_hidden=False,
            show_extensions=True,
            show_parent=True,
            show_preview=True,
            preview_width=(42, 20, 65),
            file_sort=["natural", "alphabetical", "mtime", "size", "extension"],
            folders_first=True,
            file_mouse=True,
        ),
        "Tabs": dict(new_tab=["Current folder", "Home"], restore_tabs=False),
        "Archives": dict(
            archive_paths=["Selected roots", "Full paths", "Flat"],
            extract_to="",
            archive_format=["zip", "7z", "tar.gz", "tar.xz", "tar.bz2", "tar"],
        ),
        "Files and drives": dict(confirm_trash=True, external_only=True),
    },
    "Startup": {
        "Session processes": dict(picom=True, dunst=True, pipewire=True, copyq=True, tracker=True)
    },
    "Display": {"Power & scale": dict(display_sleep=(15, 0, 180), dpi=(96, 72, 240))},
    "Notifications": {
        "Dunst": dict(
            quiet=False,
            origin=[
                "top-right",
                "top-left",
                "top-center",
                "bottom-right",
                "bottom-left",
                "bottom-center",
            ],
            width=(350, 240, 700),
            notification_padding=(14, 4, 32),
            radius=(12, 0, 24),
            notification_font="Noto Sans",
            show_icons=True,
            notification_color="",
            critical_color="",
        ),
        "Timeout in seconds · zero stays open": dict(
            low=(3, 0, 60), normal=(5, 0, 60), critical=(0, 0, 180)
        ),
    },
    "Terminal": {
        "Kitty": dict(
            terminal="kitty",
            terminal_font="",
            copy_on_select=False,
            terminal_theme=["Follow desktop", *THEMES],
            terminal_bg="",
            terminal_fg="",
            terminal_size=(12, 8, 28),
            terminal_padding=(14, 0, 60),
            opacity=(96, 50, 100),
            cursor_shape=["Beam", "Block", "Underline"],
            scrollback=(10000, 0, 100000),
        ),
        "Bash": dict(
            fastfetch=False,
            prompt=["Existing", "Compact", "Directory"],
            history=["Existing", "Ignore duplicates", "Append"],
        ),
    },
    "Power": {
        "Lock & battery": dict(
            lock_minutes=(0, 0, 180),
            lid=["Lock only", "System policy"],
            lock_color="",
            battery_alerts=True,
        )
    },
}
FIELDS = {k: v for page in PAGES.values() for group in page.values() for k, v in group.items()}
COLORS = {k for k in FIELDS if k.endswith("_color")} | {
    "accent",
    "bar_text",
    "terminal_bg",
    "terminal_fg",
}
LOCAL = {"pdf_reader", "startup", "custom", "extract_to", *APPS}


def defaults():
    return dict(
        version=2,
        **{k: (v[0] if isinstance(v, (list, tuple)) else v) for k, v in FIELDS.items()},
        modules=MODULES.copy(),
        bindings={},
        custom=[],
        startup=[],
        rules=[
            dict(match=s, workspace=0, floating=True, monitor=-1)
            for s in ("Gimp", "satr-quick", "zdwm-control-center")
        ],
    )


def require(ok, message):
    if not ok:
        raise ValueError(message)


def command(text):
    require(type(text) is str and text.isprintable() and len(text) < 1024, "Invalid command")
    args = shlex.split(text)
    require(args and args[0] and not args[0].startswith("-"), "Enter an executable and arguments")
    return [os.path.expanduser(x) for x in args]


def validate(raw):
    cfg = defaults()
    require(type(raw) is dict and not raw.keys() - cfg.keys(), "Unknown setting or profile format")
    cfg.update(raw)
    # Existing installations may have a custom launcher. Keep it usable.
    if cfg["terminal"] == "alacritty":
        cfg["terminal"] = "kitty"
    require(
        type(cfg["version"]) is int and cfg["version"] in (1, 2), "Unsupported settings version"
    )
    cfg["version"] = 2
    for k, spec in FIELDS.items():
        v = cfg[k]
        valid = type(v) is type(default_value(spec))
        if k == "files":
            command(v)
        elif valid and isinstance(spec, list):
            valid = v in spec
        if valid and isinstance(spec, tuple):
            valid = spec[1] <= v <= spec[2]
        if valid and isinstance(spec, str):
            if k in COLORS:
                valid = not v or re.fullmatch("#[a-fA-F0-9]{6}", v)
            elif k in APPS:
                command(v)
            elif k == "pdf_reader":
                valid = v in ("Zathura", "Unmanaged") or re.fullmatch(
                    r"[A-Za-z0-9_.+-]{1,180}\.desktop", v
                )
            elif k == "extract_to":
                valid = not v or (v.isprintable() and Path(v).is_absolute() and len(v) < 4096)
            elif k == "terminal_font" and not v:
                valid = True
            elif k == "wallpaper":
                valid = not v or (
                    v.isprintable()
                    and Path(v).is_absolute()
                    and Path(v).suffix.lower() in (".svg", ".jpg", ".jpeg", ".png", ".webp")
                )
            elif k == "labels":
                valid = len(v.split()) == 9 and all(
                    re.fullmatch(r"[\w-]{1,4}", s) for s in v.split()
                )
            elif k == "pinned":
                valid = re.fullmatch(r"[1-9 ]{0,18}", v)
            elif k == "clock":
                valid = re.fullmatch(
                    r"([\w :.,/-]|%[aAbBcdDeFgGhHIjklmMpPrRsSTuUVwWxXyYzZ%]){1,40}", v
                )
            else:
                valid = re.fullmatch(r"[\w .+-]{1,64}", v) and v.strip()
        require(valid, "Invalid " + k.replace("_", " "))
    for k in ("modules", "rules", "custom", "startup"):
        require(type(cfg[k]) is list and len(cfg[k]) <= 64, "Invalid " + k)
    m = cfg["modules"]
    require(
        all(v in MODULES for v in m) and len(m) == len(set(m)),
        "Check status module names and duplicates",
    )
    require(
        type(cfg["bindings"]) is dict and cfg["bindings"].keys() <= ACTIONS.keys(),
        "Unknown shortcut action",
    )
    require(len(cfg["custom"]) <= MAX_CUSTOM, "Too many custom shortcuts")
    for item in cfg["rules"]:
        require(
            type(item) is dict
            and set(item) == {"match", "workspace", "floating", "monitor"}
            and type(item["match"]) is str
            and re.fullmatch(r"[\w .+-]{1,60}", item["match"])
            and type(item["floating"]) is bool
            and type(item["workspace"]) is int
            and 0 <= item["workspace"] <= 9
            and type(item["monitor"]) is int
            and -1 <= item["monitor"] <= 31,
            "Invalid window rule",
        )
    used = set()
    for k in ("startup", "custom"):
        for item in cfg[k]:
            require(
                type(item) is dict
                and set(item)
                == ({"command", "key"} if k == "custom" else {"command", "delay", "enabled"}),
                "Invalid " + k + " entry",
            )
            args = tuple(command(item["command"]))
            if k == "startup":
                require(
                    type(item["enabled"]) is bool
                    and type(item["delay"]) is int
                    and 0 <= item["delay"] <= 600,
                    "Invalid startup delay or switch",
                )
                if item["enabled"]:
                    require(
                        args not in used
                        and not (
                            Path(args[0]).name in ("dunst", "picom", "pipewire", "copyq")
                            and cfg[Path(args[0]).name]
                        ),
                        "Duplicate startup command",
                    )
                    used.add(args)
    seen = {}
    for _, name, key in entries(cfg):
        require(type(key) is str, "Invalid shortcut")
        if key:
            value = parse(key)
            require(value not in seen, f"{key} conflicts with {seen.get(value)}")
            require(
                not (
                    cfg["keyboard"] == "us,eg"
                    and cfg["switch"] == "win_space_toggle"
                    and value == parse("Super+space")
                ),
                "Super+space switches keyboard layouts",
            )
            seen[value] = name
    return cfg


def default_value(spec):
    return spec[0] if isinstance(spec, (list, tuple)) else spec


def load(path=None):
    if path is None:
        path = FILE
    if path == FILE and not path.exists():
        return defaults()
    require(path.is_file() and path.stat().st_size <= 262144, "Invalid settings file")
    raw = tomllib.loads(path.read_text())
    require(bool(raw), "Empty settings file")
    return validate(raw)


def portable(cfg):
    return {k: v for k, v in cfg.items() if k not in LOCAL}


def imported(path, current):
    raw = tomllib.loads(path.read_text()) if path.stat().st_size <= 262144 else None
    require(
        raw and not raw.keys() & LOCAL,
        "Only portable profiles are accepted. Commands and startup entries stay local.",
    )
    return validate(current | raw)
