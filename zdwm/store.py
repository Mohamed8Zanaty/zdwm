"""Locked edits with optimistic concurrency, snapshots and atomic publication."""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import socket
import tempfile
import time
import tomllib
from pathlib import Path

import tomli_w

from .model import (
    CONFIG,
    FILE,
    GEN,
    HISTORY,
    PAGES,
    PROFILES,
    STATE,
    defaults,
    load,
    portable,
    require,
    validate,
)
from .typography import CONTROLS


def digest(data):
    return hashlib.sha256(data).hexdigest()


def revision():
    return digest(FILE.read_bytes()) if FILE.exists() else ""


def write(path, data, mode=0o600):
    require(
        not path.is_symlink() and (not path.exists() or path.is_file()),
        "Unsafe destination " + str(path),
    )
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        tmp = Path(folder) / "value"
        with tmp.open("wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())
            f.flush()
            os.fsync(f.fileno())
        tmp.chmod(mode)
        os.replace(tmp, path)


@contextlib.contextmanager
def lock(name="settings", *, shared=False, wait=True):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / (name + ".lock")).open("a") as f:
        mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
        try:
            fcntl.flock(f, mode if wait else mode | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise ValueError("A zdwm session is still active") from e
        yield


def snapshot(data):
    path = HISTORY / (time.strftime("%Y%m%d-%H%M%S") + "-" + str(time.time_ns()) + ".toml")
    write(path, data)
    return path


def backup():
    with lock():
        return snapshot(FILE.read_bytes() if FILE.exists() else tomli_w.dumps(load()))


def history():
    return sorted(HISTORY.glob("*.toml"), reverse=True)


def profile(name):
    require(
        re.fullmatch(r"[\w -]{1,64}", name) and name.strip(),
        "Choose a simple profile name",
    )
    return PROFILES / (name + ".toml")


def save_profile(name, c):
    with lock():
        path = profile(name)
        require(not path.exists(), "That profile already exists")
        write(path, tomli_w.dumps(portable(validate(c))))


def switch(link, target):
    with tempfile.TemporaryDirectory(dir=link.parent) as folder:
        tmp = Path(folder) / "link"
        tmp.symlink_to(target)
        os.replace(tmp, link)


def contact(message):
    address = os.environ.get("ZDWM_SOCKET")
    if not address:
        return
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(25)
        s.connect(address)
        s.sendall(message.encode())
        reply = s.recv(4096).decode()
        if reply == "Unknown setting or profile format" and message.startswith("reload "):
            # A pre-migration supervisor is pinned to its old model until login.
            # The file profiles are already published. Report the pending window
            # manager revision through doctor instead of discarding valid settings.
            import sys

            print("Desktop settings pending next login (older zdwm supervisor).", file=sys.stderr)
            return
        require(reply == "ok", reply or "Session did not acknowledge the change")


def consistent(c):
    from .render import render

    if not GEN.is_symlink() or (GEN / "fastfetch.enabled").is_file() != c["fastfetch"]:
        return False
    return all(
        (GEN / key).is_file() and (GEN / key).read_text() == text
        for key, text in render(c, revision()).items()
    )


def backup_apps(files):
    """Retain originals and their modes, including an explicit absent-file record."""
    if not files:
        return
    folder = STATE / "applications" / str(time.time_ns())
    index = {}
    for i, (path, (old, data, mode)) in enumerate(files.items()):
        if old is not None:
            write(folder / str(i), old)
        index[str(path)] = dict(
            original=str(i) if old is not None else None,
            mode=mode,
            installed=digest(data) if data is not None else None,
        )
    write(folder / "index.json", json.dumps(index, indent=2))


def originals(qt_only=False):
    """Undo only uninterrupted chains of our own changes. Keep later user edits."""
    seen = {}
    untouched = set()
    for path in sorted((STATE / "applications").glob("*/index.json"), reverse=True):
        for filename, info in json.loads(path.read_text()).items():
            target = Path(filename)
            if qt_only and target.name not in ("qt5ct.conf", "qt6ct.conf", "kdeglobals"):
                continue
            if target in untouched or target.is_symlink() or not target.is_file():
                continue
            current, data, _ = seen.get(target, (None, None, None))
            if target not in seen:
                current = data = target.read_bytes()
            if data is None or digest(data) != info["installed"]:
                untouched.add(target)
                continue
            original = info["original"]
            prior = (path.parent / original).read_bytes() if original else None
            seen[target] = (current, prior, info["mode"])
    return seen


def restore_apps(dry=False):
    for target, (_, data, mode) in originals().items():
        if dry:
            print("Restore", target)
        elif data is None:
            target.unlink()
        else:
            write(target, data, mode)


def apply(cfg, expected=None, *, repair=False, live=True):
    from . import integrations
    from .render import render, wall

    c = validate(cfg)
    require(wall(c).is_file(), "Wallpaper unavailable. Select another image.")
    if c["wallpaper"]:
        import subprocess

        result = subprocess.run(["feh", "--list", wall(c)], capture_output=True, timeout=10)
        require(
            result.returncode == 0 and len(result.stdout.splitlines()) >= 2,
            "Wallpaper could not be decoded",
        )
    with lock():
        before = revision()
        require(
            expected is None or expected == before,
            "Settings changed in another window. Reload before applying.",
        )
        require(not (CONFIG / "renders").is_symlink(), "Unexpected renders symlink")
        require(
            not FILE.is_symlink() and (not GEN.exists() or GEN.is_symlink()),
            "Unexpected zdwm configuration path",
        )
        old = FILE.read_bytes() if before else None
        # Omit the default so the running 2.0.0 supervisor can still read the projection.
        saved = c.copy()
        base = defaults()
        for key in (
            "fastfetch",
            *CONTROLS,
            "terminal_font",
            "copy_on_select",
            *(k for group in PAGES["PDF Reader"].values() for k in group),
            *(k for group in PAGES["File Picker"].values() for k in group),
            *(k for group in PAGES["File Manager"].values() for k in group if k != "files"),
        ):
            if saved[key] == base[key]:
                del saved[key]
        data = tomli_w.dumps(saved).encode()
        if old:
            try:
                if (
                    load() == c
                    and tomllib.loads(old.decode()).get("version") == 2
                    and tomllib.loads(old.decode()).get("terminal") != "alacritty"
                ):
                    data = old
            except ValueError:
                if not repair:
                    raise
        rev = digest(data)
        outputs = render(c, rev)
        plan = integrations.plan(c, outputs)
        if not c["qt_theme"] and old and not repair and load()["qt_theme"]:
            plan.files.update(originals(qt_only=True))
        if before == rev and not plan.files and consistent(c):
            if live:
                integrations.reload_kitty()
            return rev
        CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
        previous = GEN.readlink() if GEN.is_symlink() else None
        releases = CONFIG / "renders"
        releases.mkdir(mode=0o700, exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=releases, prefix=rev[:10] + "-"))
        for key, text in outputs.items():
            write(folder / key, text)
        require(revision() == before, "Configuration changed during rendering")
        if old is not None:
            snapshot(old)
        backup_apps(plan.files)
        written = []
        try:
            switch(GEN, folder)
            for path, (original, content, mode) in plan.files.items():
                require(
                    (path.read_bytes() if path.exists() else None) == original,
                    f"{path} changed during apply",
                )
                if content is None:
                    path.unlink()
                else:
                    write(path, content, mode)
                written.append(path)
                require(
                    (path.read_bytes() if path.exists() else None) == content,
                    f"Verification failed for {path}",
                )
            if old != data:
                write(FILE, data)
            if live:
                contact("reload " + rev)
                integrations.reload_kitty()
                old_reader = previous / "zathurarc" if previous else None
                integrations.pdf_config.reload_readers(
                    outputs["zathurarc"],
                    old_reader.read_text() if old_reader and old_reader.is_file() else "",
                )
        except BaseException:
            for path in reversed(written):
                original, content, mode = plan.files[path]
                if (path.read_bytes() if path.is_file() else None) == content:
                    if original is None:
                        path.unlink()
                    else:
                        write(path, original, mode)
            if previous:
                switch(GEN, previous)
            elif GEN.is_symlink():
                GEN.unlink()
            if old is not None:
                write(FILE, old)
            elif FILE.exists():
                FILE.unlink()
            if previous and live:
                contact("reload " + (GEN / "wm").read_text().splitlines()[0].split()[1])
                integrations.reload_kitty()
            raise
        return rev


def zdown_shortcut(c):
    from .bindings import MAX_CUSTOM, entries, parse

    key = "Super+Shift+d"
    if len(c["custom"]) < MAX_CUSTOM and not any(
        name == "zdown" or parse(chord) == parse(key) for _, name, chord in entries(c)
    ):
        c["custom"].append({"key": key, "command": "zdown"})
        return True
    return False


def initialize(source):
    """Migrate user-owned v1 selections once, without modifying the original files."""
    rev = revision()
    c = load()
    zdown_shortcut(c)
    # Only migrate the previous built-in default once. Respect a later switch back.
    if rev and not (CONFIG / "live/kitty.conf").exists() and c["files"] == "dolphin":
        c["files"] = "zdwm-files"
    legacy = STATE.parent / "zanaty-dwm"
    if not rev:
        last = legacy / "wallpaper-name"
        if last.is_file():
            name = last.read_text().strip()
            image = source / "wallpapers" / name
            if (
                name == Path(name).name
                and image.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".svg")
                and image.is_file()
                and not image.is_symlink()
            ):
                data = image.read_bytes()
                path = CONFIG / "wallpapers" / (digest(data) + image.suffix)
                if not path.exists():
                    write(path, data)
                c["wallpaper"] = str(path)
        for item in ("ac-switch.disabled", "music-player"):
            path = legacy / item
            if path.is_file() and not (STATE / item).exists() and path.stat().st_size < 1024:
                write(STATE / item, path.read_bytes())
    return apply(c, rev, live=False)
