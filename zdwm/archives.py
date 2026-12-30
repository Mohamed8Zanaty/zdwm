"""Read archive headers and stream only selected regular files into a directory fd."""

import ctypes
import errno
import getpass
import json
import os
import re
import secrets
import shutil
import stat
import subprocess as sp
import tarfile
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

import libarchive
from libarchive.exception import ArchiveError

from .files import clean, local, pick, picker_env
from .model import load, require

MAX_FILES = 100_000
MAX_OUTPUT = 8 << 30
MAX_NAMES = 32 << 20
DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY


def safe_name(value):
    require(
        isinstance(value, str) and value.isprintable() and "\\" not in value,
        "Unsafe or undecodable archive name",
    )
    name = PurePosixPath(value)
    require(
        not name.is_absolute() and ".." not in name.parts and not re.match("^[a-zA-Z]:", str(name)),
        "Unsafe archive path",
    )
    require(len(name.parts) <= 64 and len(value) <= 4096, "Archive path is too long")
    return name


@contextmanager
def entries(path, password=None):
    raw = path.suffix.lower() in (".gz", ".xz", ".bz2", ".zst", ".lzma") and not (
        path.stem.lower().endswith(".tar")
    )
    with libarchive.file_reader(
        str(path), format_name="raw" if raw else "all", passphrase=password
    ) as reader:

        def stream():
            names = 0
            for index, entry in enumerate(reader):
                name = safe_name(path.stem if raw else entry.pathname)
                names += len(str(name))
                require(
                    index < MAX_FILES and names <= MAX_NAMES, "Archive index exceeds safety limit"
                )
                require(
                    (entry.isdir or entry.isreg) and not entry.islnk and not entry.issym,
                    f"Refusing link or special entry {name}",
                )
                if not name.parts and entry.isdir:
                    continue
                require(name.parts, "Empty member name")
                if raw:
                    require(reader.filter_names, "Unrecognized compressed stream")
                yield name, entry

        yield stream()


def catalog(path, password=None):
    require(path.is_file(), "Choose an archive file")
    result = {}
    explicit = set()
    with entries(path, password) as stream:
        for name, entry in stream:
            require(name not in explicit, "Duplicate member " + str(name))
            explicit.add(name)
            for parent in name.parents:
                if not parent.parts:
                    continue
                require(result.setdefault(parent, None) is None, "File used as a directory")
            if not entry.isdir:
                require(name not in result, "Directory used as a file")
            result[name] = None if entry.isdir else entry.size if entry.size is not None else -1
            require(len(result) <= MAX_FILES, "Too many archive paths")
    require(result, "Empty or unsupported archive")
    return result


def plan(index, chosen, mode):
    roots = {safe_name(str(path)) for path in chosen}
    require(roots and roots <= index.keys(), "Selection is no longer present")
    result = {}
    seen = set()
    total = 0
    for name, size in index.items():
        root = next((p for p in reversed([name, *name.parents]) if p in roots), None)
        if root is None:
            continue
        if mode == "Flat" and size is None:
            continue
        dest = (
            name
            if mode == "Full paths"
            else PurePosixPath(name.name)
            if mode == "Flat"
            else name.relative_to(root.parent)
        )
        require(dest not in seen, "Two entries would have the same name. Use full paths.")
        seen.add(dest)
        result[name] = dest
        total += max(0, size or 0)
    require(total <= MAX_OUTPUT, "Selection exceeds 8 GiB. Choose a smaller set.")
    return result, total


@contextmanager
def directory(root, parts):
    fd = os.dup(root)
    try:
        for part in parts:
            try:
                os.mkdir(part, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def publish(source, target, parent=None):
    """Atomic no-clobber on Linux, including removable media without hard links."""
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename:
        base = parent if parent is not None else -100  # Linux AT_FDCWD
        if rename(base, os.fsencode(source), base, os.fsencode(target), 1) == 0:  # RENAME_NOREPLACE
            return
        error = ctypes.get_errno()
        if error not in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
            raise OSError(error, os.strerror(error), str(target))
    os.link(source, target, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)


@contextmanager
def output(parent, name, confirm):
    """Publish complete data only. Never follow destination links or truncate originals."""
    try:
        existing = os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        existing = None
    if existing:
        require(stat.S_ISREG(existing.st_mode), "Destination is a link or special file")
        if not confirm(name):
            yield None
            return
    temp = ".zdwm-" + secrets.token_hex(12)
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600, dir_fd=parent)
    try:
        with os.fdopen(fd, "wb") as f:
            yield f
        if existing:
            current = os.stat(name, dir_fd=parent, follow_symlinks=False)
            require(os.path.samestat(existing, current), "Destination changed during extraction")
            os.replace(temp, name, src_dir_fd=parent, dst_dir_fd=parent)
        else:
            publish(temp, name, parent)
    finally:
        try:
            os.unlink(temp, dir_fd=parent)
        except FileNotFoundError:
            pass


def extract(
    path,
    chosen,
    destination,
    mode="Selected roots",
    *,
    password=None,
    confirm=lambda _: False,
    progress=None,
):
    index = catalog(path, password)
    targets, total = plan(index, chosen, mode)
    root = os.open(destination, DIRECTORY)
    used = written = 0
    try:
        budget = min(MAX_OUTPUT, shutil.disk_usage(root).free - (64 << 20))
        require(total <= budget, "Insufficient free space (64 MiB reserve)")
        with entries(path, password) as stream:
            for name, entry in stream:
                target = targets.pop(name, None)
                if not target:
                    continue
                require(entry.isdir == (index[name] is None), "Archive changed")
                if entry.isdir:
                    with directory(root, target.parts):
                        pass
                    continue
                with (
                    directory(root, target.parts[:-1]) as parent,
                    output(parent, target.name, confirm) as f,
                ):
                    if f is None:
                        continue
                    for block in entry.get_blocks(128 * 1024):
                        used += len(block)
                        require(used <= budget, "Expansion limit reached")
                        f.write(block)
                        if progress:
                            progress(used, total, name)
                    require(index[name] < 0 or f.tell() == index[name], "Truncated member")
                    written += 1
                if not targets:
                    break
        require(
            all(index[name] is None for name in targets), "Members disappeared during extraction"
        )
        for name, target in targets.items():
            with directory(root, target.parts):
                pass
        return written
    finally:
        os.close(root)


def create(paths, target, kind, level):
    paths = [Path(os.path.abspath(p)) for p in paths]
    require(paths and len({p.name for p in paths}) == len(paths), "Select distinct top-level names")
    require(
        all(p.name and not p.is_symlink() and (p.is_file() or p.is_dir()) for p in paths),
        "Select regular files or folders",
    )
    target = target.absolute()
    require(not target.exists() and not target.is_symlink(), "Choose a new archive filename")
    require(
        all(not target.resolve().is_relative_to(p.resolve()) for p in paths),
        "Choose a destination outside the selection",
    )
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        tmp = Path(folder) / ("archive." + kind)
        if kind in ("7z", "zip"):
            require(
                len({p.parent for p in paths}) == 1, "Use TAR for selections from different folders"
            )
            sp.run(
                [
                    shutil.which("7z") or "7zz",
                    "a",
                    "-t" + kind,
                    "-mx=" + str(level),
                    "-snl",
                    "-spd",
                    str(tmp),
                    "--",
                    *["./" + p.name for p in paths],
                ],
                cwd=paths[0].parent,
                check=True,
            )
        else:
            mode = {"tar": "w", "tar.gz": "w:gz", "tar.bz2": "w:bz2", "tar.xz": "w:xz"}[kind]
            opts = (
                {} if kind == "tar" else {"preset" if kind == "tar.xz" else "compresslevel": level}
            )
            with tarfile.open(tmp, mode, **opts) as dest:
                for path in paths:
                    dest.add(path, arcname=path.name)
        publish(tmp, target)


def ask_overwrite(name):
    return input(f"Replace existing {clean(name)}? [y/N] ").lower() == "y"


def view(path, name, password):
    with tempfile.TemporaryDirectory(prefix="zdwm-view-") as folder:
        extract(path, [name], folder, "Flat", password=password)
        file = Path(folder) / name.name
        mime = sp.check_output(["file", "-b", "--mime-type", file], text=True).strip()
        if mime in ("image/png", "image/jpeg", "image/webp", "image/gif"):
            sp.run(["kitten", "icat", file], check=True)
            input("Enter to return ")
        elif mime == "application/pdf":
            pdf = Path(folder) / "preview.txt"
            require(pdf != file, "Unexpected filename")
            sp.run(["pdftotext", "-l", "20", file, pdf], check=True, timeout=10)
            pager(pdf)
        elif mime.startswith("text/") or mime in ("application/json", "application/xml"):
            pager(file)
        else:
            input(f"No passive viewer for {mime}. Extract to use another app. Enter to return ")


def pager(file):
    sp.run(
        ["less", "--", file],
        env=dict(os.environ, LESSSECURE="1", LESSOPEN="", LESSCLOSE="", LESS=""),
        check=True,
    )


def browse(path, index):
    """Use fzf as a view on an in-memory hierarchy. Labels are never parsed as paths."""
    state = Path(os.environ["ZDWM_QUEUE"]).with_name("browser")
    cwd = PurePosixPath(".")
    search = False
    position = 1
    if state.is_file():
        source, folder, cursor = json.loads(state.read_text())
        if source == str(path) and PurePosixPath(folder) in index:
            cwd, position = PurePosixPath(folder), cursor
    while True:
        names = sorted(
            (p for p in index if search or p.parent == cwd),
            key=lambda p: (index[p] is not None, str(p).casefold()),
        )
        rows = []
        for i, name in enumerate(names):
            size = index[name]
            label = str(name) if search else name.name
            meta = "Folder" if size is None else f"{size:,} B" if size >= 0 else "Stream"
            rows.append(f"{i}\t{meta:>15}   {label}{'/' if size is None else ''}\n")
        if not rows:
            input("Empty folder. Enter to go back ")
            cwd = cwd.parent
            continue
        if cwd.parts and not search:
            rows.append("-1\t            ↑   ../\n")
        header = "Enter open   Tab mark   Ctrl+E extract   Ctrl+Y queue for paste\nCtrl+F search all   Alt+Left up   Esc return"
        result = sp.run(
            [
                "fzf",
                "--multi",
                "--layout=reverse",
                "--border",
                "--delimiter=\\t",
                "--with-nth=2..",
                "--prompt",
                clean(path.name) + " / " + ("Search" if search else str(cwd)) + "  › ",
                "--header",
                header,
                "--bind",
                f"start:pos({position})",
                "--expect=ctrl-e,ctrl-y,ctrl-f,alt-left",
            ],
            text=True,
            input="".join(rows),
            stdout=sp.PIPE,
            env=picker_env(),
        )
        if result.returncode:
            return None
        key, *lines = result.stdout.splitlines()
        ids = [int(line.split("\t")[0]) for line in lines]
        chosen = [names[i] for i in ids if i >= 0]
        if key == "ctrl-f":
            search, position = not search, 1
        elif key == "alt-left" or not chosen:
            cwd, search, position = cwd.parent, False, 1
        elif key in ("ctrl-e", "ctrl-y") or len(chosen) > 1:
            from .store import write

            write(
                state,
                json.dumps([str(path), str(chosen[0].parent), ids[0] + 1 if not search else 1]),
            )
            return key, chosen
        elif index[chosen[0]] is None:
            cwd, search, position = chosen[0], False, 1
        else:
            position = ids[0] + 1
            yield chosen[0]


def fingerprint(path):
    s = path.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]


def interactive(op, paths):
    cfg = load()
    if op == "--compress":
        kinds = ["zip", "7z", "tar.gz", "tar.xz", "tar.bz2", "tar"]
        kinds.remove(cfg["archive_format"])
        kind = pick("Format", [cfg["archive_format"], *kinds])
        if not kind:
            return
        level = pick("Compression", ["5 Balanced", "1 Fast", "9 Small"]) if kind != "tar" else "0"
        if not level:
            return
        value = input(f"Destination filename (.{kind}, blank cancels)  ")
        if value:
            target = local(value if value.endswith("." + kind) else value + "." + kind)
            create(paths, target, kind, int(level[0]))
        return
    queue = Path(os.environ["ZDWM_QUEUE"])
    password = None
    if op == "--archive":
        path = local(paths[0])
        print("Reading archive directory…  Ctrl+C cancels", flush=True)
        try:
            index = catalog(path)
        except ArchiveError as e:
            if not re.search("password|passphrase|encrypted", str(e), re.I):
                raise
            password = getpass.getpass("Archive password  ")
            index = catalog(path, password)
        browser = browse(path, index)
        while True:
            try:
                member = next(browser)
            except StopIteration as done:
                if not done.value:
                    return
                key, chosen = done.value
                break
            try:
                view(path, member, password)
            except ArchiveError as e:
                if not re.search("password|passphrase|encrypted", str(e), re.I):
                    raise
                password = getpass.getpass("Archive password  ")
                view(path, member, password)
        if key == "ctrl-y":
            from .store import write

            write(queue, json.dumps([str(path), fingerprint(path), list(map(str, chosen))]))
            sp.run(["ya", "emit", "unyank"])
            return
        base = Path(cfg["extract_to"] or Path.cwd())
        value = input(f"Destination or new folder [{clean(base)}]  ")
        dest = local(value) if value else base
    else:
        source, identity, chosen = json.loads(queue.read_text())
        path = Path(source)
        require(fingerprint(path) == identity, "Archive changed. Select the entries again.")
        dest = Path.cwd()
    modes = ["Selected roots", "Full paths", "Flat"]
    modes.remove(cfg["archive_paths"])
    mode = pick("Extract to " + str(dest), [cfg["archive_paths"], *modes])
    if not mode:
        return
    dest.mkdir(mode=0o700, exist_ok=True)
    last = 0

    def progress(used, total, name):
        nonlocal last
        if time.monotonic() - last > 0.15:
            print(
                f"\r{used:,} / {total or '?'} bytes  {clean(name)[:50]}    Ctrl+C cancels",
                end="",
                flush=True,
            )
            last = time.monotonic()

    try:
        count = extract(
            path, chosen, dest, mode, password=password, confirm=ask_overwrite, progress=progress
        )
    except ArchiveError as e:
        if password or not re.search("password|passphrase|encrypted", str(e), re.I):
            raise
        count = extract(
            path,
            chosen,
            dest,
            mode,
            password=getpass.getpass("Archive password  "),
            confirm=ask_overwrite,
            progress=progress,
        )
    if op == "--extract":
        queue.unlink()
    print(f"\nExtracted {count} file(s)")
