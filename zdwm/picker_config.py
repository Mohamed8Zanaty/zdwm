"""Reversible, desktop-specific portal and toolkit preferences."""

import configparser
import re
from pathlib import Path

from . import model

INTERFACE = "org.freedesktop.impl.portal.FileChooser"
PREF = "widget.use-xdg-desktop-portal.file-picker"
MARK = "# zdwm FileChooser "
ROUTE = INTERFACE + "=zdwm;gtk"


def portal_path():
    return model.CONFIG.parent / "xdg-desktop-portal/dwm-portals.conf"


def portal_config(text, enabled, inherited=""):
    # Save the exact displaced line inline so edits to other interfaces survive.
    managed = re.compile(r"(?m)^" + MARK + r"(.*)\n" + re.escape(ROUTE) + r"\n")
    if managed.search(text):
        if enabled:
            return text
        return managed.sub(lambda m: m[1] + "\n" if m[1] else "", text)
    if not enabled:
        return text
    if not text:
        text = inherited or "[preferred]\n"
    section = re.search(r"(?ms)^\[preferred\][ \t]*\n(.*?)(?=^\[|\Z)", text)
    if not section:
        text = text.rstrip() + "\n[preferred]\n"
        return portal_config(text, True)
    body = section[1]
    key = re.search(r"(?m)^[ \t]*" + re.escape(INTERFACE) + r"[ \t]*=.*$", body)
    block = MARK + (key[0] if key else "") + "\n" + ROUTE + "\n"
    if key:
        body = body[: key.start()] + block + body[key.end() :].removeprefix("\n")
    else:
        body = block + body
    return text[: section.start(1)] + body + text[section.end(1) :]


def firefox_profiles():
    # Only the installation defaults, never arbitrary external profile paths.
    for base in (model.CONFIG.parent / "mozilla/firefox", model.HOME / ".mozilla/firefox"):
        ini = configparser.RawConfigParser(strict=False)
        try:
            ini.read(base / "profiles.ini")
        except configparser.Error:
            continue
        defaults = {ini[s].get("Default") for s in ini if s.startswith("Install")}
        for section in ini:
            fields = ini[section]
            name = fields.get("Path", "")
            if not section.startswith("Profile") or fields.get("IsRelative") != "1":
                continue
            chosen = name in defaults if defaults else fields.get("Default") == "1"
            if not chosen:
                continue
            folder = base / name
            if (
                name
                and name == Path(name).name
                and name != ".."
                and folder.is_dir()
                and not folder.is_symlink()
                and not (folder / "user.js").is_symlink()
            ):
                yield folder / "user.js"


def firefox_config(text, enabled, previous):
    # Firefox persists user.js in prefs.js. Reapply the previous integer on
    # rollback without ever editing a browser-owned prefs.js, even while open.
    pattern = (
        r'(?m)^// zdwm picker, previous ([012])\nuser_pref\("' + re.escape(PREF) + r'", [012]\);\n'
    )
    match = re.search(pattern, text)
    if match:
        previous = match[1]
    elif not enabled:
        return text
    else:
        values = re.findall(r'user_pref\("' + re.escape(PREF) + r'",\s*([012])\)', text)
        if values:
            previous = values[-1]
        if previous == "1":
            return text
    value = "1" if enabled else previous
    block = f'// zdwm picker, previous {previous}\nuser_pref("{PREF}", {value});\n'
    if match:
        return text[: match.start()] + block + text[match.end() :]
    return text + ("" if not text or text.endswith("\n") else "\n") + block


def qt_dialogs(text, enabled):
    # Leave non-default toolkit selections alone.
    pair = "# zdwm picker\nstandard_dialogs=xdgdesktopportal"
    if not enabled:
        return text.replace(pair, "standard_dialogs=default")
    if not re.search(r"(?m)^standard_dialogs\s*=", text):
        return text.replace("[Appearance]\n", "[Appearance]\n" + pair + "\n", 1)
    return re.sub(r"(?m)^standard_dialogs=default$", pair, text)


def configure(plan, enabled):
    path = portal_path()
    fallback = path.with_name("portals.conf")
    inherited = fallback.read_text() if not path.exists() and fallback.is_file() else ""
    if enabled or path.is_file():
        plan.add("FileChooser", path, lambda text: portal_config(text, enabled, inherited))
    for user in firefox_profiles():
        if user.with_name("lock").is_symlink():
            plan.reopen.append("Apply settings after closing Firefox for picker preferences")
            continue
        prefs = user.with_name("prefs.js")
        values = re.findall(
            r'user_pref\("' + re.escape(PREF) + r'",\s*([012])\)',
            prefs.read_text(errors="replace") if prefs.is_file() else "",
        )
        previous = values[-1] if values else "2"
        if enabled or user.exists():
            plan.add(
                "Firefox picker",
                user,
                lambda text, old=previous: firefox_config(text, enabled, old),
            )
            plan.reopen.append("Firefox for picker preferences")
