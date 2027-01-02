"""Render the two application profiles from the desktop palette."""

import os
import tomllib
from pathlib import Path

import tomli_w

from . import model


def cache_dir():
    base = Path(os.environ.get("XDG_CACHE_HOME", ""))
    return (base if base.is_absolute() else model.HOME / ".cache") / "zdwm/yazi"


def kitty(c, p):
    values = dict(
        font_family=c["terminal_font"] or c["mono"],
        font_size=c["terminal_size"],
        window_padding_width=f"{c['terminal_padding'] * 72 / c['dpi']:g}",
        background_opacity=c["opacity"] / 100,
        scrollback_lines=c["scrollback"],
        cursor_shape=c["cursor_shape"].lower(),
        copy_on_select="yes" if c["copy_on_select"] else "no",
        foreground=c["terminal_fg"] or p["text"],
        background=c["terminal_bg"] or p["background"],
        cursor=p["primary"],
        cursor_text_color=p["on_accent"],
        selection_background=p["selection"],
        selection_foreground=p["text"],
        active_tab_foreground=p["on_accent"],
        active_tab_background=p["primary"],
        inactive_tab_foreground=p["muted"],
        inactive_tab_background=p["surface"],
        active_border_color=p["focus"],
        inactive_border_color=p["border"],
        url_color=p["info"],
    )
    values.update({f"color{i}": color for i, color in enumerate(p["ansi"])})
    base = (model.ROOT / "config/kitty/kitty.conf").read_text()
    return (
        base
        + f"symbol_map U+0600-U+06FF,U+0750-U+077F,U+08A0-U+08FF,U+FB50-U+FDFF,U+FE70-U+FEFF {c['arabic_font']}\n"
        + "".join(f"{k} {v}\n" for k, v in values.items())
    )


def theme(p):
    accent = dict(fg=p["on_accent"], bg=p["primary"], bold=True)
    muted = dict(fg=p["muted"], bg=p["surface"])
    selected = dict(fg=p["text"], bg=p["selection"], bold=True)
    plain = dict(open="", close="")
    kinds = [
        {"mime": "**/image/*", "fg": p["warning"]},
        {"mime": "**/{video,audio}/*", "fg": p["ansi"][5]},
        {"mime": "**/application/{zip,rar,7z*,tar,gzip,xz,zstd,bzip*,archive}", "fg": p["error"]},
        {"mime": "**/application/{pdf,doc,rtf}", "fg": p["secondary"]},
        {"url": "*", "is": "orphan", "fg": p["error"]},
        {"url": "*", "is": "exec", "fg": p["success"]},
        {"url": "*/", "fg": p["info"], "bold": True},
    ]
    return dict(
        mgr=dict(
            cwd=dict(fg=p["primary"], bold=True),
            border_style=dict(fg=p["border"]),
            count_selected=accent,
            count_copied=selected,
        ),
        tabs=dict(active=accent, inactive=muted, sep_inner=plain, sep_outer=plain),
        mode=dict(normal_main=accent, normal_alt=muted, select_main=selected, select_alt=muted),
        indicator=dict(current=selected, parent=muted, preview=dict(underline=True)),
        status=dict(overall=muted, progress_normal=accent, progress_error=dict(fg=p["error"])),
        confirm=dict(border=dict(fg=p["focus"]), title=dict(fg=p["primary"])),
        notify=dict(title_error=dict(fg=p["error"])),
        filetype=dict(rules=kinds),
    )


def overlay(base, extra):
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            overlay(base[key], value)
        else:
            base[key] = value


def yazi(c, p):
    folder = model.ROOT / "config/yazi"
    files = {
        "yazi/" + str(path.relative_to(folder)): path.read_text() for path in folder.rglob("*.lua")
    }
    config = tomllib.loads((folder / "yazi.toml").read_text())
    if Path(model.command(c["player"])[0]).name == "mpv":
        config["open"]["prepend_rules"].insert(
            0, {"mime": "video/*", "use": ["mpv", "play", "reveal"]}
        )
    parent = 16 if c["show_parent"] else 0
    preview = c["preview_width"] if c["show_preview"] else 0
    config["mgr"] = dict(
        ratio=[parent, 100 - parent - preview, preview],
        sort_by=c["file_sort"],
        sort_dir_first=c["folders_first"],
        show_hidden=c["show_hidden"],
        linemode="size",
        mouse_events=["click", "scroll", "drag"] if c["file_mouse"] else [],
    )
    config["preview"]["cache_dir"] = str(cache_dir())
    keys = tomllib.loads((folder / "keymap.toml").read_text())
    bindings = keys["mgr"]["prepend_keymap"]
    for i in range(1, 10):
        bindings.append(dict(on=f"<A-{i}>", run=f"tab_switch {i - 1}", desc=f"Tab {i}"))
    for k in ("d", "<Delete>"):
        bindings.append(
            dict(
                on=k, run="remove" if c["confirm_trash"] else "remove --force", desc="Move to trash"
            )
        )
    # Kitty can reload indexed colors in a live TUI. Reserve this range only
    # inside the file manager, leaving terminals and shell programs untouched.
    roles = [
        "primary",
        "on_accent",
        "muted",
        "surface",
        "text",
        "selection",
        "warning",
        "error",
        "secondary",
        "success",
        "info",
        "border",
        "focus",
        "background",
    ]
    indexed = {key: str(i) for i, key in enumerate(roles, start=232)}
    indexed["ansi"] = [str(i) for i in range(16)]
    files["files.conf"] = "".join(f"color{indexed[key]} {p[key]}\n" for key in roles)
    files["files.conf"] += f"foreground {p['text']}\nbackground {p['background']}\n"
    for name, data in (("theme", theme(indexed)), ("keymap", keys), ("yazi", config)):
        local = model.CONFIG / "yazi" / (name + ".toml")
        if local.is_file():
            overlay(data, tomllib.loads(local.read_text()))
        files["yazi/" + name + ".toml"] = tomli_w.dumps(data)
    return files


def picker(c, p):
    # A separate keymap also keeps arbitrary normal-mode overrides out of dialogs.
    folder = model.ROOT / "config/picker"
    files = {
        "picker/" + str(path.relative_to(folder)): path.read_text()
        for path in folder.rglob("*")
        if path.is_file()
    }
    preview = c["preview_width"] if c["picker_preview"] else 0
    settings = tomllib.loads((model.ROOT / "config/yazi/yazi.toml").read_text())
    settings.pop("open")
    settings.pop("opener")
    settings["mgr"] = dict(
        ratio=[16, 84 - preview, preview],
        sort_by=c["file_sort"],
        sort_dir_first=True,
        show_hidden=c["picker_hidden"],
        mouse_events=["click", "scroll"],
        linemode="size",
    )
    settings["preview"]["cache_dir"] = str(cache_dir())
    files["picker/yazi.toml"] = tomli_w.dumps(settings)
    files["picker/theme.toml"] = tomli_w.dumps(theme(p))
    files["picker/plugins/media.yazi/main.lua"] = (
        model.ROOT / "config/yazi/plugins/media.yazi/main.lua"
    ).read_text()
    files["picker/kitty.conf"] = (
        kitty(dict(c, opacity=100, terminal_padding=8, terminal_fg="", terminal_bg=""), p)
        + """clear_all_shortcuts yes
map ctrl+shift+v paste_from_clipboard
confirm_os_window_close 0
remember_window_size no
"""
    )
    return files
