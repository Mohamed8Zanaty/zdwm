"""Local-file validation and Kitty launch for a single portal request."""

import fnmatch
import json
import mimetypes
import os
import re
import subprocess as sp
from pathlib import Path

from . import model
from .model import require
from .store import write

CLASS = "zdwm-yazi-picker"


def request_path(value):
    if value:
        path = os.fsdecode(bytes(value).removesuffix(b"\0"))
        if path.startswith("/") and "\0" not in path:
            return Path(path)


def initial(options, remember):
    current = request_path(options.get("current_file"))
    folder = request_path(options.get("current_folder"))
    name = options.get("current_name") or (current.name if current else "")
    if not name.isprintable() or "/" in name or name in (".", "..") or len(name) > 255:
        name = ""
    last = model.STATE / "picker-directory"
    previous = None
    if remember and last.is_file():
        previous = request_path(last.read_bytes())
    for path in (current and current.parent, folder, previous, model.HOME):
        if path and path.is_dir() and os.access(path, os.R_OK | os.X_OK):
            return path, name
    raise ValueError("No accessible starting folder")


def filters(options):
    items = list(options.get("filters", []))
    selected = options.get("current_filter")
    if selected:
        if selected in items:
            items.remove(selected)
        items.insert(0, selected)
    return items


def matches(path, rules):
    mime = mimetypes.guess_type(path.name, strict=False)[0]
    for kind, pattern in rules:
        if kind == 0 and fnmatch.fnmatchcase(path.name, pattern):
            return True
        if kind == 1:
            if not mime:
                from gi.repository import Gio

                mime = Gio.content_type_guess(str(path), None)[0]
            if fnmatch.fnmatchcase(mime, pattern):
                return True
    return False


def read_selection(root, *, confirmed=True):
    # Yazi joins paths with LF, which is itself legal in a filename. Use the
    # NUL-delimited manifest for boundaries and require both outputs to agree.
    raw = (root / "intent").read_bytes()
    index, overwrite, *names = raw.split(b"\0")
    require(names and all(names), "Empty selection")
    if confirmed:
        require((root / "chosen").read_bytes() == b"\n".join(names), "Unconfirmed selection")
    paths = [Path(os.fsdecode(name)) for name in names]
    require(all(p.is_absolute() and ".." not in p.parts for p in paths), "Non-local selection")
    require(len(set(paths)) == len(paths), "Duplicate selection")
    return paths, int(index), overwrite == b"yes"


def check_filter():
    """Called by Yazi with no personal filenames in the process arguments."""
    require(os.getenv("ZDWM_PICKER"), "Filter checks run inside the picker")
    root = Path(os.environ["ZDWM_PICKER"])
    paths, index, _ = read_selection(root, confirmed=False)
    rules = json.loads((root / "options").read_text())["filters"]
    require(0 < index <= len(rules), "Invalid filter")
    return int(not all(matches(p, rules[index - 1][1]) for p in paths))


def validate(root, settings):
    paths, index, overwrite = read_selection(root)
    require(settings["multiple"] or len(paths) == 1, "Single item required")
    rules = settings["filters"]
    require(0 <= index <= len(rules), "Invalid filter")
    for path in paths:
        if settings["save"]:
            require(path.parent.is_dir() and not path.is_dir(), "Invalid save destination")
            if os.path.lexists(path):
                require(overwrite and path.is_file(), "Overwrite not confirmed")
        elif settings["directory"]:
            require(path.is_dir(), "Select a directory")
        else:
            require(path.is_file(), "Select a file")
        if index:
            require(matches(path, rules[index - 1][1]), "File type mismatch")
    return paths, rules[index - 1] if index else None


def parent_id(window):
    match = re.fullmatch(r"x11:(?:0x)?([\da-fA-F]{1,8})", window)
    return int(match[1], 16) if match else 0


def launch(root, method, parent, title, options, cfg):
    save = method == "SaveFile"
    directory = not save and options.get("directory", False)
    multiple = not save and options.get("multiple", False)
    folder, name = initial(options, cfg["picker_remember"])
    rules = [] if directory else filters(options)
    settings = dict(save=save, directory=directory, multiple=multiple, filters=rules)
    write(root / "options", json.dumps(settings))
    # Labels are data. Never interpolate any portal input into a shell or Lua.
    labels = [
        "".join(c for c in label if c.isprintable())[:36] or "File type" for label, _ in rules
    ]
    write(root / "labels", "\0".join(labels))
    caption = (
        "Save As"
        if save
        else "Select " + ("Folder" if directory else "File") + ("s" if multiple else "")
    )
    title = "".join(c for c in title if c.isprintable()).strip()[:96]
    if title and title.casefold() != caption.casefold():
        caption += " · " + title
    profile = model.GEN / "picker"
    env = dict(
        os.environ,
        YAZI_CONFIG_HOME=str(profile),
        ZDWM_PICKER=str(root),
        ZDWM_PICK_MODE="save" if save else "folder" if directory else "file",
        ZDWM_PICK_MULTI=str(int(multiple)),
        ZDWM_PICK_NAME=name,
        YAZI_LOG="off",
    )
    for key in ("YAZI_ID", "YAZI_LEVEL", "ZDWM_RESTORE", "KITTY_LISTEN_ON"):
        env.pop(key, None)
    env["PATH"] = os.pathsep.join(
        [str(model.ROOT / "bin"), str(model.HOME / ".local/bin"), *os.get_exec_path()]
    )
    cmd = [
        "kitty",
        "--config",
        profile / "kitty.conf",
        "--class",
        CLASS,
        "--name",
        f"{CLASS}-{parent_id(parent):x}",
        "--title",
        caption,
        "yazi",
        "--chooser-file",
        root / "chosen",
        "--",
        folder,
    ]
    child = sp.Popen(
        cmd, env=env, stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, start_new_session=True
    )
    return child, settings
