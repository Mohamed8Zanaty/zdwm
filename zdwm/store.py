"""Locked edits with optimistic concurrency, snapshots and atomic publication."""

import contextlib
import fcntl
import hashlib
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
    PROFILES,
    STATE,
    load,
    portable,
    require,
    validate,
)
from .render import render, wall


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
    path = HISTORY / (
        time.strftime("%Y%m%d-%H%M%S") + "-" + str(time.time_ns()) + ".toml"
    )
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
        require(reply == "ok", reply or "Session did not acknowledge the change")


def consistent(c):
    if not GEN.is_symlink():
        return False
    return all(
        (GEN / key).is_file() and (GEN / key).read_text() == text
        for key, text in render(c, revision()).items()
    )


def apply(cfg, expected=None, *, repair=False, live=True):
    c = validate(cfg)
    require(wall(c).is_file(), "Wallpaper unavailable. Select another image.")
    if c["wallpaper"]:
        import subprocess

        result = subprocess.run(
            ["feh", "--list", wall(c)], capture_output=True, timeout=10
        )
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
        data = tomli_w.dumps(c).encode()
        if old:
            try:
                if load() == c and tomllib.loads(old.decode()).get("version") == 2:
                    data = old
            except ValueError:
                if not repair:
                    raise
        rev = digest(data)
        if before == rev and consistent(c):
            return rev
        outputs = render(c, rev)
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
        try:
            switch(GEN, folder)
            if old != data:
                write(FILE, data)
            if live:
                contact("reload " + rev)
        except BaseException:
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
            raise
        return rev


def initialize(source):
    """Migrate user-owned v1 selections once, without modifying the original files."""
    rev = revision()
    c = load()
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
            if (
                path.is_file()
                and not (STATE / item).exists()
                and path.stat().st_size < 1024
            ):
                write(STATE / item, path.read_bytes())
    return apply(c, rev, live=False)
