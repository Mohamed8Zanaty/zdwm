"""Plan changes to application-owned files before publishing a desktop theme."""

import configparser
import os
import re
import shutil
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import model, mpv_config, pdf_config, picker_config, xournal_config
from .model import require
from .render import palette


def directory_default(text, desktop):
    # Change only the directory key, preserving comments and all other associations.
    section = re.search(r"(?ms)^\[Default Applications\][ \t]*\n(.*?)(?=^\[|\Z)", text)
    if not section:
        return text.rstrip() + "\n[Default Applications]\ninode/directory=" + desktop + ";\n"
    body = section[1]
    line = "inode/directory=" + desktop + ";"
    body, count = re.subn(r"(?m)^inode/directory[ \t]*=.*$", line, body)
    if not count:
        body = line + "\n" + body
    return text[: section.start(1)] + body + text[section.end(1) :]


def external_terminal(text, p):
    text = codium(text, p) or text
    key = '"terminal.external.linuxExec"'
    if key in text:
        return re.sub(
            r'("terminal\.external\.linuxExec"\s*:\s*)"(?:/usr/bin/)?alacritty"', r'\1"kitty"', text
        )
    return re.sub(
        r"(?m)^([ \t]*\{)", r'\1\n    "terminal.external.linuxExec": "kitty",', text, count=1
    )


BASH_HOOK = """# zdwm Fastfetch
if [[ $- == *i* && ${SHLVL:-1} -eq 1 && -f "${XDG_CONFIG_HOME:-$HOME/.config}/zdwm/generated/fastfetch.enabled" ]] && command -v fastfetch >/dev/null; then
    fastfetch
fi
# end zdwm Fastfetch"""
LEGACY_HOOK = re.compile(
    r"(?m)^# Zanaty Fastfetch\nif \[\[ \$- == \*i\* && \$SHLVL -eq 1 \]\]; then\n[ \t]*fastfetch\nfi$"
)


def bash_config(text):
    if BASH_HOOK in text:
        return text
    if LEGACY_HOOK.search(text):
        return LEGACY_HOOK.sub(lambda _: BASH_HOOK, text, count=1)
    return text.rstrip("\n") + ("\n" if text else "") + BASH_HOOK + "\n"


def starship(text, p):
    # Migrate just the original Zanaty prompt. Style names stay stable when
    # switching themes, so equal colors in one palette can diverge in another.
    if "[palettes.zdwm]" not in text:
        if not ("[╭─](#00DFA2)" in text and "[╰─](#00DFA2)" in text):
            return None
        if "palette" in tomllib.loads(text):
            return None
        for color, name in zip(
            "00DFA2 82AAFF C792EA FFCB6B 8795A1 FF5370".split(),
            "primary info branch warning muted error".split(),
        ):
            text = text.replace("#" + color, "zdwm_" + name)
        text = re.sub(r"(?m)^add_newline = true$", "add_newline = false", text)
        text = 'palette = "zdwm"\n' + text.rstrip() + "\n\n[palettes.zdwm]\n"
    roles = {k: p[k] for k in ("primary", "info", "warning", "muted", "error")}
    roles["branch"] = p["ansi"][5]
    colors = "".join(f'zdwm_{k} = "{v}"\n' for k, v in roles.items())
    text = re.sub(
        r"(?m)^\[palettes\.zdwm\]\n(?:zdwm_\w+ = .*\n)*", "[palettes.zdwm]\n" + colors, text
    )
    require(tomllib.loads(text).get("palette") == "zdwm", "Check Starship palette selection")
    return text


def codium(text, p):
    # Only claim the marked legacy block. Leave the selected extension,
    # language preferences, comments and other customizations intact.
    match = re.search(
        r'// (?:Zanaty Emerald|zdwm) Theme\s*"workbench.colorCustomizations"\s*:\s*\{([^{}]*)\}',
        text,
    )
    if not match:
        return None
    roles = {
        "background": "editor.background tab.activeBackground panel.background terminal.background",
        "surface": "sideBar.background activityBar.background statusBar.background titleBar.activeBackground tab.inactiveBackground",
        "text": "editor.foreground sideBar.foreground titleBar.activeForeground terminal.foreground tab.activeForeground",
        "primary": "activityBar.foreground activityBarBadge.background statusBar.foreground tab.activeBorderTop editorCursor.foreground editorLineNumber.activeForeground terminalCursor.foreground focusBorder button.background progressBar.background",
        "on_accent": "activityBarBadge.foreground button.foreground",
        "selection": "editor.selectionBackground list.activeSelectionBackground",
        "elevated": "editor.lineHighlightBackground",
        "muted": "tab.inactiveForeground editorLineNumber.foreground",
        "border": "panel.border sideBar.border",
    }
    values = {key: p[role] for role, keys in roles.items() for key in keys.split()}
    values.update(
        {
            "terminal.ansi" + key: color
            for key, color in zip(
                "Black Red Green Yellow Blue Magenta Cyan White BrightBlack BrightRed BrightGreen BrightYellow BrightBlue BrightMagenta BrightCyan BrightWhite".split(),
                p["ansi"],
            )
        }
    )
    body = match[1]
    for key, color in values.items():
        pattern = r'("' + re.escape(key) + r'"\s*:\s*)"#[a-fA-F0-9]{6,8}"'
        if '"' + key + '"' in body:
            body = re.sub(pattern, lambda m, color=color: m[1] + '"' + color + '"', body)
        else:
            body = f'\n        "{key}": "{color}",' + body
    return (
        text[: match.start(1)].replace("// Zanaty Emerald Theme", "// zdwm Theme")
        + body
        + text[match.end(1) :]
    )


def kde_config(text, template):
    # Remove only old Zanaty color overrides from the lookup path by replacing
    # their color values. Keep file dialogs, font, preview and icon preferences.
    if "ForegroundActive=0,223,162" not in text and "# zdwm colors" not in text:
        return None
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = str
    cfg.read_string(template)

    def replace(match):
        section, body = match.groups()
        for key, value in cfg[section].items():
            body = re.sub(r"(?m)^" + key + r"=.*$", key + "=" + value, body)
        return match[0][: match.start(2) - match.start()] + body

    text = re.sub(
        r"(?ms)^\[(Colors:(?:Button|Complementary|Header|Selection|Tooltip|View|Window))\](?:\[Inactive\])?\n(.*?)(?=^\[|\Z)",
        replace,
        text,
    )
    return text if "# zdwm colors" in text else "# zdwm colors\n" + text


def qt_config(text, template):
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.optionxform = str
    cfg.read_string(template)
    if not text:
        return template
    # Keep arbitrary Qt settings and fonts, including escaped QByteArrays.
    if not re.search(r"(?m)^\[Appearance\]\s*$", text):
        text += "\n[Appearance]\n"
    for key, value in cfg["Appearance"].items():
        section = re.search(r"(?ms)^\[Appearance\][^\n]*\n(.*?)(?=^\[|\Z)", text)
        require(section, "Invalid Qt Appearance section")
        body = section[1]
        body, count = re.subn(
            r"(?m)^" + key + r"\s*=.*$", lambda _, pair=key + "=" + value: pair, body
        )
        if not count:
            body = key + "=" + value + "\n" + body
        text = text[: section.start(1)] + body + text[section.end(1) :]
    cfg.read_string(text)
    return text


@dataclass
class Plan:
    files: dict = field(default_factory=dict)
    unsupported: list = field(default_factory=list)
    configured: list = field(default_factory=list)
    reopen: list = field(default_factory=list)

    def add(self, name, path, transform):
        require(not path.is_symlink(), f"{name} · refusing to replace symlink {path}")
        old = path.read_bytes() if path.exists() else None
        try:
            text = transform(old.decode() if old is not None else "")
        except (ValueError, configparser.Error) as e:
            raise ValueError(f"{name} · {path} · {e}") from e
        if text is None:
            self.unsupported.append(name + " (no managed block)")
            return
        if name not in self.configured:
            self.configured.append(name)
        data = text.encode()
        if old != data:
            mode = path.stat().st_mode & 0o777 if old is not None else 0o600
            self.files[path] = (old, data, mode)


def plan(c, files):
    cfg, live = model.CONFIG.parent, model.CONFIG / "live"
    result = Plan()
    picker_config.configure(result, c["picker_enabled"])
    xournal_config.desktop(result, model.HOME, model.DATA.parent)
    p = palette(c)
    result.add("Kitty", live / "kitty.conf", lambda _: files["kitty.conf"])
    result.add("Yazi", live / "files.conf", lambda _: files["files.conf"])
    include = "include ../zdwm/live/kitty.conf"
    result.add(
        "Kitty",
        cfg / "kitty/kitty.conf",
        lambda text: text if include in text.splitlines() else include + "\n" + text,
    )
    desktop = {"zdwm-files": "zdwm-files.desktop", "dolphin": "org.kde.dolphin.desktop"}.get(
        c["files"]
    )
    result.add("Zathura", cfg / "zathura/zathurarc", pdf_config.configure)
    result.add("MPV", cfg / "mpv/mpv.conf", mpv_config.configure)
    reader = {"Zathura": pdf_config.ENTRY, "Unmanaged": None}.get(c["pdf_reader"], c["pdf_reader"])
    use_mpv = Path(model.command(c["player"])[0]).name == "mpv"

    def associations(text):
        if desktop:
            text = directory_default(text, desktop)
        text = pdf_config.associations(text, reader)
        if use_mpv:
            text = pdf_config.associations(text, "mpv.desktop", mpv_config.VIDEO_MIMES)
        return text

    if desktop or reader or use_mpv:
        result.add("Default applications", cfg / "mimeapps.list", associations)
    result.reopen.append("Yazi for changes to layout and key bindings")
    result.add("Bash", model.HOME / ".bashrc", bash_config)
    star = cfg / "starship.toml"
    if star.is_file():
        result.add("Starship", star, lambda text: starship(text, p))
    editor = cfg / "VSCodium/User/settings.json"
    if editor.is_file():
        result.add("VSCodium", editor, lambda text: external_terminal(text, p))
    if c["qt_theme"]:
        for ct in ("qt5ct", "qt6ct"):
            key = f"{ct}/{ct}.conf"
            if shutil.which(ct) or (cfg / key).exists():
                result.add(
                    ct,
                    cfg / key,
                    lambda text, key=key: picker_config.qt_dialogs(
                        qt_config(text, files["xdg/" + key]), c["picker_enabled"]
                    ),
                )
            else:
                result.unsupported.append(ct)
        if (cfg / "kdeglobals").is_file():
            result.add(
                "KDE colors",
                cfg / "kdeglobals",
                lambda text: kde_config(text, files["xdg/kdeglobals"]),
            )
        result.reopen.append("Dolphin with a loaded stylesheet")
    else:
        for ct in ("qt5ct", "qt6ct"):
            path = cfg / ct / (ct + ".conf")
            if path.is_file() and not path.is_symlink():
                result.add(ct, path, lambda text: picker_config.qt_dialogs(text, False))
    if c["gtk_theme"]:
        result.configured.append("GTK 2/3/4")
        result.reopen.append("GTK 2")
        if os.getenv("GTK_THEME"):
            result.reopen.append("GTK apps after removing GTK_THEME")
    return result


def kitty_processes():
    # Match only this user's desktop and home. Never signal a starting process
    # before Kitty has blocked SIGUSR1 for its signalfd reader.
    import signal

    if not os.getenv("DISPLAY") or not os.getenv("ZDWM_SOCKET"):
        return
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid() or (proc / "comm").read_text().strip() != "kitty":
                continue
            env = (proc / "environ").read_bytes().split(b"\0")
            if not all(os.fsencode(k + "=" + os.environ[k]) in env for k in ("DISPLAY", "HOME")):
                continue
            caught = int(re.search(r"SigBlk:\s*(\w+)", (proc / "status").read_text())[1], 16)
            if caught & (1 << (signal.SIGUSR1 - 1)):
                yield int(proc.name)
        except OSError:
            continue


def reload_kitty():
    import signal

    for pid in kitty_processes():
        try:
            fd = os.pidfd_open(pid)
            try:
                if Path(f"/proc/{pid}/comm").read_text().strip() == "kitty":
                    signal.pidfd_send_signal(fd, signal.SIGUSR1)
            finally:
                os.close(fd)
        except OSError:
            continue
