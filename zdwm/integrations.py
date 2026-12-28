"""Plan changes to application-owned files before publishing a desktop theme."""

import configparser
import functools
import json
import os
import re
import shutil
import subprocess as sp
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import tomli_w

from . import model
from .model import require
from .render import palette


def alacritty_path(c):
    config = model.CONFIG.parent
    paths = [
        config / "alacritty/alacritty.toml",
        config / "alacritty.toml",
        model.HOME / ".config/alacritty/alacritty.toml",
        model.HOME / ".alacritty.toml",
    ]
    argv = model.command(c["terminal"])
    if Path(argv[0]).name == "alacritty":
        for i, arg in enumerate(argv[1:], 1):
            if arg in ("-e", "--command"):
                break
            if arg == "--config-file" or arg.startswith("--config-file="):
                path = Path(
                    arg.split("=", 1)[1] if "=" in arg else argv[i + 1] if i + 1 < len(argv) else ""
                )
                if path == model.GEN / "alacritty.toml":
                    break
                require(
                    path.is_absolute() and path.suffix == ".toml",
                    "Use an absolute Alacritty TOML path",
                )
                paths.insert(0, path)
                break
    return next((path for path in paths if path.is_file()), paths[0])


def terminal_config(text, live):
    data = tomllib.loads(text)
    general = data.setdefault("general", {})
    imports = general.get("import", data.pop("import", []))
    require(
        isinstance(imports, list) and all(isinstance(x, str) for x in imports),
        "Invalid Alacritty imports",
    )
    base, colors = (str(live / name) for name in ("terminal.toml", "colors.toml"))
    general["import"] = [base, *(i for i in imports if i not in (base, colors)), colors]
    general["live_config_reload"] = True
    data.pop("live_config_reload", None)
    # Local tables win over all imports. Keep unrelated options and indexed colors.
    local = data.get("colors", {})
    for key in (
        "primary",
        "normal",
        "bright",
        "dim",
        "selection",
        "cursor",
        "vi_mode_cursor",
        "search",
        "hints",
        "line_indicator",
        "footer_bar",
    ):
        local.pop(key, None)
    if not local:
        data.pop("colors", None)
    if data == tomllib.loads(text):
        return text
    return tomli_w.dumps(data)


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
    p = palette(c)
    for name in ("colors.toml", "terminal.toml"):
        result.add("Alacritty", live / name, lambda _, name=name: files[name])
    result.add("Alacritty", alacritty_path(c), lambda text: terminal_config(text, live))
    if not supports_ipc():
        result.unsupported.append("Alacritty IPC verification")
    result.add("Bash", model.HOME / ".bashrc", bash_config)
    star = cfg / "starship.toml"
    if star.is_file():
        result.add("Starship", star, lambda text: starship(text, p))
    editor = cfg / "VSCodium/User/settings.json"
    if editor.is_file():
        result.add("VSCodium", editor, lambda text: codium(text, p))
    if c["qt_theme"]:
        for ct in ("qt5ct", "qt6ct"):
            key = f"{ct}/{ct}.conf"
            if shutil.which(ct) or (cfg / key).exists():
                result.add(
                    ct, cfg / key, lambda text, key=key: qt_config(text, files["xdg/" + key])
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
    if c["gtk_theme"]:
        result.configured.append("GTK 2/3/4")
        result.reopen.append("GTK 2")
        if os.getenv("GTK_THEME"):
            result.reopen.append("GTK apps after removing GTK_THEME")
    return result


@functools.lru_cache(maxsize=1)
def supports_ipc():
    try:
        return (
            sp.run(
                ["alacritty", "msg", "get-config", "--help"], capture_output=True, timeout=2
            ).returncode
            == 0
        )
    except (OSError, sp.SubprocessError):
        return False


def sockets():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    display = os.environ.get("DISPLAY")
    if not (runtime and display and os.getenv("ZDWM_SOCKET")):
        return []
    result = []
    for sock in Path(runtime).glob("Alacritty-" + display + "-*.sock"):
        pid = sock.stem.rsplit("-", 1)[-1]
        try:
            if (
                pid.isdecimal()
                and sock.is_socket()
                and sock.stat().st_uid == os.getuid()
                and Path("/proc", pid, "comm").read_text().strip() == "alacritty"
            ):
                result.append(sock)
        except OSError:
            continue  # process exited or left a stale socket
    return result


def ipc(sock, action, *args):
    cmd = ["alacritty", "msg", "-s", str(sock), action, "-w", "-1", *args]
    r = sp.run(cmd, capture_output=True, text=True, timeout=2)
    require(r.returncode == 0, r.stderr.strip() or "IPC failed")
    return r.stdout


def assignments(colors, prefix="colors"):
    for key, value in colors.items():
        path = prefix + "." + key
        if isinstance(value, dict):
            yield from assignments(value, path)
        else:
            yield path + "=" + json.dumps(value)


def terminal_errors(files, reload=False):
    if not supports_ipc():
        return []
    expected = tomllib.loads(files["colors.toml"])["colors"]
    errors = []
    for sock in sockets():

        def matches(sock=sock):
            data = json.loads(ipc(sock, "get-config"))["colors"]
            for key, group in expected.items():
                actual = data.get(key)
                if key in ("cursor", "vi_mode_cursor"):
                    group = dict(foreground=group["text"], background=group["cursor"])
                elif key == "selection":
                    group = dict(foreground=group["text"], background=group["background"])
                if (
                    json.dumps(actual, sort_keys=True).lower()
                    != json.dumps(group, sort_keys=True).lower()
                ):
                    return False
            return True

        try:
            if matches():
                continue
            if reload:
                time.sleep(0.2)
                if matches():
                    continue
                # 2.0.0 windows watched a retired symlink target. Update just
                # colors, leaving the process, its commands and font overrides intact.
                ipc(sock, "config", *assignments(expected))
                time.sleep(0.05)
            if not matches():
                errors.append(f"Alacritty {sock.name} · live colors differ")
        except (ValueError, OSError, KeyError, sp.SubprocessError) as e:
            if sock.exists():
                errors.append(f"Alacritty {sock.name} · {e}")
    return errors
