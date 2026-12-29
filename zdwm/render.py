"""Create data files only. No editable values are interpolated into shell code."""

import configparser
import json
import re
import tomllib
from pathlib import Path

import tomli_w

from .bindings import entries, parse
from .model import GEN, LAYOUTS, MODULES, ROOT, command, require
from .typography import ROLES, description, resolve

PALETTES = tomllib.loads((ROOT / "themes/palettes.toml").read_text())


def rgb(s):
    return tuple(bytes.fromhex(s[1:]))


def blend(a, b, weight):
    return "#" + bytes(round(x * (1 - weight) + y * weight) for x, y in zip(rgb(a), rgb(b))).hex()


def palette(c):
    p = PALETTES[c["theme"]].copy()
    if c["accent"]:
        p.update(primary=c["accent"], focus=c["accent"])
    if c["mode"] != "Automatic" and (c["mode"] == "Light") != (c["theme"] == "desert-bloom"):
        base = PALETTES["desert-bloom" if c["mode"] == "Light" else "emerald-midnight"]
        accent = p["primary"]
        p = base.copy()
        p["primary"] = p["focus"] = blend(accent, p["text"], 0.48)
        p["selection"] = blend(p["background"], accent, 0.22)
    p["on_accent"] = (
        "#101514"
        if sum(v * k for v, k in zip(rgb(p["primary"]), (0.299, 0.587, 0.114))) > 145
        else "#ffffff"
    )
    return p


def wall(c):
    return Path(c["wallpaper"]) if c["wallpaper"] else ROOT / "wallpapers" / (c["theme"] + ".svg")


def wm(c, p, revision):
    flags = [
        c["border_width"],
        c["snap"],
        c["show_bar"],
        c["position"] == "Top",
        c["master_percent"],
        c["masters"],
        LAYOUTS.index(c["layout"]),
        c["inner_gap"],
        c["outer_gap"],
        c["smart_gaps"],
        c["padding"],
        c["hide_empty"],
        sum(1 << (int(n) - 1) for n in set(c["pinned"].replace(" ", ""))),
        ["Rounded", "Underline", "Pill"].index(c["indicator"]),
        c["bar_height"],
        c["bar_padding"],
        c["follow_mouse"],
        c["center_floating"],
        c["float_new"],
        c["fullscreen_lock"],
        c["show_title"],
        c["show_layout"],
        c["previews"],
        c["touchpad"],
        c["mouse_modifier"] == "Alt",
    ]
    rows = [
        "ZDWM2 " + revision,
        " ".join(str(int(x)) for x in flags),
        f"{c['bar_font']}:size={c['bar_size']}",
    ]
    for i, label in enumerate(c["labels"].split(), 1):
        rows.append(str(["Default", *LAYOUTS].index(c[f"workspace_{i}"])) + " " + label)
    bg = c["bar_color"] or p["background"]
    fg = c["bar_text"] or p["text"]
    accent = c["active_color"] or p["primary"]
    normal = c["border_color"] or p["border"]
    colors = [
        (fg, bg, normal),
        (p["on_accent"], p["primary"], c["focus_color"] or p["focus"]),
        (accent, p["selection"], normal),
    ]
    colors.extend(
        (ink, bg, normal)
        for ink in (
            p["error"],
            *(blend(bg, p["selection"], n / 4) for n in (1, 2, 3)),
            p["muted"],
            *(
                p[k]
                for k in "primary secondary warning info success warning text error muted".split()
            ),
        )
    )
    rows.extend(" ".join(t) for t in colors)
    rows.append(" ".join(map(str, [len(c["modules"]), *(MODULES.index(s) for s in c["modules"])])))
    rows.append(str(len(c["rules"])))
    for rule in c["rules"]:
        tag = rule["workspace"]
        rows.append(
            f"{1 << (tag - 1) if tag else 0} {int(rule['floating'])} {rule['monitor']} {rule['match']}"
        )
    bindings = [parse(key) for _, _, key in entries(c)]
    rows.append(str(len(bindings)))
    rows.extend(f"{mask} {sym}" for mask, sym in bindings)
    return "\n".join(rows) + "\n2026\n"


def terminal(c, p):
    if c["terminal_theme"] != "Follow desktop":
        p = palette(dict(c, theme=c["terminal_theme"], mode="Automatic", accent=""))
    t = tomllib.loads((ROOT / "config/alacritty/alacritty.toml").read_text())
    t["window"].update(
        padding=dict(x=c["terminal_padding"], y=c["terminal_padding"]), opacity=c["opacity"] / 100
    )
    for k in ("normal", "bold", "italic"):
        t["font"][k]["family"] = c["mono"]
    t["font"]["size"] = float(c["terminal_size"])
    t["cursor"]["style"]["shape"] = c["cursor_shape"]
    t["scrolling"]["history"] = c["scrollback"]
    names = "black red green yellow blue magenta cyan white".split()
    t["general"] = dict(live_config_reload=True)
    fg = c["terminal_fg"] or p["text"]
    bg = c["terminal_bg"] or p["background"]
    accent = dict(foreground=p["on_accent"], background=p["primary"])
    selected = dict(foreground=p["text"], background=p["selection"])
    t["colors"] = dict(
        primary=dict(
            background=bg, foreground=fg, dim_foreground=blend(fg, bg, 0.22), bright_foreground=fg
        ),
        cursor=dict(text=p["on_accent"], cursor=p["primary"]),
        vi_mode_cursor=dict(text=p["background"], cursor=p["secondary"]),
        search=dict(matches=selected, focused_match=accent),
        hints=dict(start=accent, end=selected),
        line_indicator=selected,
        footer_bar=selected,
        dim=dict(zip(names, [blend(col, bg, 0.2) for col in p["ansi"][:8]])),
        selection=dict(background=p["selection"], text=p["text"]),
        normal=dict(zip(names, p["ansi"][:8])),
        bright=dict(zip(names, p["ansi"][8:])),
    )
    return tomli_w.dumps(t)


def bashrc(c, p):
    lines = ["if [[ -f ~/.bashrc ]]; then source ~/.bashrc; fi"]
    if c["prompt"] != "Existing":
        code = ";".join(map(str, rgb(p["primary"])))
        label = r"\W" if c["prompt"] == "Compact" else r"\w"
        lines.append(r"PS1='\[\e[38;2;" + code + "m\\]" + label + r" ❯\[\e[0m\] '")
    if c["history"] == "Ignore duplicates":
        lines.append("HISTCONTROL=ignoredups")
    if c["history"] == "Append":
        lines.append("shopt -s histappend")
    return "\n".join(lines) + "\n"


def notifications(c, p, fonts):
    lines = [
        "[global]",
        f'''width = {c["width"]}
origin = {c["origin"]}
offset = (14, {c["bar_height"] + 10})
padding = {c["notification_padding"]}
horizontal_padding = {c["notification_padding"]}
frame_width = 2
corner_radius = {c["radius"]}
font = {c["notification_font"]} {c["font_size"]}
icon_position = {"left" if c["show_icons"] else "off"}
max_icon_size = 36
notification_limit = 4
progress_bar_min_width = 120
progress_bar_max_width = 160
format = "<b>%s</b>\\n%b"''',
    ]
    for level, ink in [
        ("low", p["muted"]),
        ("normal", p["primary"]),
        ("critical", c["critical_color"] or p["error"]),
    ]:
        lines.extend(
            [
                f"[urgency_{level}]",
                f'background = "{c["notification_color"] or p["surface"]}"',
                f'foreground = "{p["text"]}"',
                f'frame_color = "{ink}"',
                f'highlight = "{ink}"',
                f"timeout = {c[level]}",
            ]
        )
    # Scope typography to our own status alerts. Other apps retain notification_font.
    title = description(fonts, "title")
    body = description(fonts, "body")
    lines.extend(
        [
            "[zdwm-status]",
            "appname = Emerald",
            f'format = "<span font_desc=\'{title}\'>%s</span>\\n<span font_desc=\'{body}\'>%b</span>"',
        ]
    )
    text = "\n".join(lines) + "\n"
    configparser.ConfigParser(interpolation=None).read_string(text)
    return text


def compositor(c, p):
    opts = {
        # Picom 13 GLX rounds both edges of an X11 border. XRender only masks the outside.
        "backend": "glx" if c["corners"] else "xrender",
        "vsync": True,
        "corner-radius": c["corners"],
        "shadow": c["shadows"],
        "shadow-color": p["shadow"],
        "shadow-radius": 15,
        "shadow-opacity": 0.28,
        "shadow-offset-x": -6,
        "shadow-offset-y": -5,
        "fading": c["fade"] and not c["reduced_motion"],
        "no-fading-openclose": not c["animate_open"],
        "fade-delta": 10,
        "fade-in-step": round(10 / c["animation_ms"], 3),
        "fade-out-step": round(10 / c["animation_ms"], 3),
    }
    if c["blur"]:
        opts.update(
            {
                "backend": "glx",
                "blur-method": "dual_kawase",
                "blur-strength": 2,
                "blur-background": True,
            }
        )
    return (
        "".join(f"{k} = {json.dumps(v)};\n" for k, v in opts.items())
        + """rules = (
  { match = "!focused"; opacity = """
        + str(c["inactive_opacity"] / 100)
        + """; },
  { match = "window_type = 'dock' || override_redirect || fullscreen"; shadow = false; corner-radius = 0; opacity = 1.0; }
);
"""
    )


def kde_colors(p):
    groups = []
    for name in ("Button", "Complementary", "Header", "Selection", "Tooltip", "View", "Window"):
        background = {"View": "background", "Selection": "selection", "Button": "elevated"}.get(
            name, "surface"
        )
        roles = dict(
            BackgroundNormal=background,
            BackgroundAlternate="elevated",
            ForegroundNormal="text",
            ForegroundActive="primary",
            ForegroundInactive="muted",
            ForegroundLink="info",
            ForegroundVisited="secondary",
            ForegroundNegative="error",
            ForegroundPositive="success",
            ForegroundNeutral="warning",
            DecorationFocus="focus",
            DecorationHover="secondary",
        )
        groups.append(f"[Colors:{name}]")
        groups.extend(key + "=" + ",".join(map(str, rgb(p[role]))) for key, role in roles.items())
    return "\n".join(groups) + "\n"


def toolkit(c, p):
    light = sum(rgb(p["background"])) > 400
    source = (
        ROOT / "config/emerald-midnight/share/themes/EmeraldMidnight/gtk-3.0/gtk.css"
    ).read_text()
    mapping = dict(
        zip(
            "101917 d4e5df 080d0c 164d3d edfffa 00dfa2 24332f 0d1614 30443e 192824 1b382f a72747 81958f 44675b 53e7be".split(),
            "surface text background selection text primary border surface border elevated hover error disabled muted secondary".split(),
        )
    )
    css = re.sub(r"#([0-9a-f]{6})", lambda m: p.get(mapping.get(m[1]), m[0]), source)
    css = css.replace(
        "color:" + p["background"] + "; border-color:" + p["primary"],
        "color:" + p["on_accent"] + "; border-color:" + p["primary"],
    )
    css = css.replace("accent_fg_color " + p["background"], "accent_fg_color " + p["on_accent"])
    css = css.replace("color:#ffffff", "color:" + p["background"])
    if light:
        css = css.replace("gtk-dark.css", "gtk.css")
    # XSettings clients reload on a name change. Keep the static alias for
    # applications inherited from a pre-2.0.1 session.
    import hashlib

    name = "zdwm-" + hashlib.sha256(css.encode()).hexdigest()[:12]
    files = {}
    for v in (3, 4):
        body = css if v == 3 else css.partition("\n")[2]
        for filename in ("gtk.css", "gtk-dark.css"):
            for alias in ("zdwm", name):
                files[f"share/themes/{alias}/gtk-{v}.0/{filename}"] = body
    files["gtkrc"] = f"""style "zdwm" {{
    bg[NORMAL] = "{p["surface"]}"
    fg[NORMAL] = "{p["text"]}"
    base[NORMAL] = "{p["background"]}"
    text[NORMAL] = "{p["text"]}"
    base[SELECTED] = "{p["selection"]}"
    text[SELECTED] = "{p["text"]}"
    bg[SELECTED] = "{p["selection"]}"
    fg[SELECTED] = "{p["text"]}"
}}
class "*" style "zdwm"
"""
    files["xsettingsd.conf"] = f'''Net/ThemeName "{name if c["gtk_theme"] else "Adwaita"}"
Net/IconThemeName "{c["icons"]}"
Gtk/FontName "{c["font"]} {c["font_size"]}"
Gtk/CursorThemeName "{c["cursor"]}"
Gtk/CursorThemeSize {c["cursor_size"]}
Gtk/EnableAnimations {int(not c["reduced_motion"])}
Xft/DPI {c["dpi"] * 1024}
'''
    files["fonts.conf"] = f"""<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig><include>/etc/fonts/fonts.conf</include>
<match><test name="lang" compare="contains"><string>ar</string></test>
<edit name="family" mode="prepend"><string>{c["arabic_font"]}</string></edit></match></fontconfig>
"""
    roles = "text elevated hover border shadow border text text text background surface shadow selection text primary secondary elevated surface elevated text muted".split()
    files["palette.conf"] = "[ColorScheme]\n" + "".join(
        state
        + "_colors="
        + ", ".join(
            "#ff" + p["disabled" if state == "disabled" and role == "text" else role][1:]
            for role in roles
        )
        + "\n"
        for state in ["active", "inactive", "disabled"]
    )
    if c["qt_theme"]:
        files["xdg/kdeglobals"] = kde_colors(p)
        files[f"{name}.conf"] = files["palette.conf"]
    # Session defaults sit below the user's own mimeapps.list in XDG lookup.
    mime = ["[Default Applications]"]
    for key, types in {
        "browser": ["x-scheme-handler/http", "x-scheme-handler/https", "text/html"],
        "editor": ["text/plain"],
        "files": ["inode/directory"],
        "player": ["video/mp4", "audio/mpeg", "video/webm"],
    }.items():
        exe = Path(command(c[key])[0]).name
        ident = {"dolphin": "org.kde.dolphin", "codium": "codium", "vlc": "vlc"}.get(exe, exe)
        if re.fullmatch(r"[a-zA-Z0-9_.+-]+", ident):
            mime.extend(t + "=" + ident + ".desktop;" for t in types)
    files["xdg/mimeapps.list"] = "\n".join(mime) + "\n"
    for ct in ("qt5ct", "qt6ct") if c["qt_theme"] else ():
        files[f"xdg/{ct}/{ct}.conf"] = f'''[Appearance]
style=Fusion
custom_palette=true
color_scheme_path={GEN}/{name}.conf
icon_theme={c["icons"]}
[Fonts]
general="{c["font"]},{c["font_size"]},-1,5,50,0,0,0,0,0"
fixed="{c["mono"]},{c["font_size"]},-1,5,50,0,0,0,0,0"
'''
    files[
        "dolphin.qss"
    ] = """QWidget { background: %s; color: %s; selection-background-color: %s; selection-color: %s; }
QAbstractItemView { background: %s; alternate-background-color: %s; }
QTabBar::tab { padding: 6px 12px; }
QTabBar::tab:selected { border-bottom: 2px solid %s; }
""" % (
        p["surface"],
        p["text"],
        p["selection"],
        p["text"],
        p["background"],
        p["elevated"],
        p["primary"],
    )
    return files


def render(c, revision):
    p = palette(c)
    files = toolkit(c, p)
    fetch = json.loads((ROOT / "config/fastfetch/config.jsonc").read_text())

    def ansi(name):
        return "38;2;" + ";".join(map(str, rgb(p[name])))

    fetch["logo"]["color"] = {
        str(i + 1): ansi(name) for i, name in enumerate(["primary", "secondary", "muted"])
    }
    fetch["display"]["color"].update(keys=ansi("primary"), title=ansi("text"))
    files["xdg/fastfetch/config.jsonc"] = json.dumps(fetch, ensure_ascii=False, indent=2)
    rasi = (ROOT / "config/rofi/emerald.rasi").read_text()
    fonts = resolve(c)
    rasi += "* {\n" + "".join(
        f'    popup-{role}: "{description(fonts, role)}";\n' for role in ROLES
    ) + "}\n"
    for a, b in zip(
        "D8E5E1 00DFA2 68877D 080D0C 101D19 123C30".split(),
        "text primary muted surface elevated selection".split(),
    ):
        rasi = rasi.replace("#" + a, p[b])
    files.update(
        {
            "wm": wm(c, p, revision),
            "launcher.rasi": rasi,
            "alacritty.toml": terminal(c, p),
            "bashrc": bashrc(c, p),
            "dunstrc": notifications(c, p, fonts),
            "picom.conf": compositor(c, p),
            "status.json": json.dumps(
                {
                    k: c[k]
                    for k in (
                        "clock",
                        "modules",
                        "keyboard",
                        "interval",
                        "battery_alerts",
                        "reduced_motion",
                    )
                }
                | {
                    "wall": str(wall(c)),
                    "palette": p,
                    "lock": c["lock_color"] or p["background"],
                    "typography": fonts,
                }
            ),
        }
    )
    require(
        all(re.fullmatch(r"#[0-9A-Fa-f]{6}", v) for k, v in p.items() if k != "ansi"),
        "Invalid palette",
    )
    terminal_data = tomllib.loads(files["alacritty.toml"])
    files["colors.toml"] = tomli_w.dumps({"colors": terminal_data.pop("colors")})
    files["terminal.toml"] = tomli_w.dumps(terminal_data)
    if c["fastfetch"]:
        files["fastfetch.enabled"] = "1\n"
    for key, text in files.items():
        if key.endswith(".toml"):
            tomllib.loads(text)
        if key.endswith((".json", ".jsonc")):
            json.loads(text)
        if key.endswith(".conf") and key.startswith(("palette", "xdg/qt")):
            configparser.ConfigParser(interpolation=None).read_string(text)
    return files
