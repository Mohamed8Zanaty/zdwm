#!/usr/bin/env python3
"""Snapshot and undo a zdwm file-manager upgrade without reverting later edits."""

import argparse
import json
import os
import subprocess as sp
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zdwm import model  # noqa: E402
from zdwm.install import CURRENT, LAST, LINKS, ZDOWN  # noqa: E402
from zdwm.picker_config import firefox_profiles, portal_path  # noqa: E402
from zdwm.store import digest, lock, switch, write  # noqa: E402


def application_paths():
    return [
        model.CONFIG.parent / "mpv/mpv.conf",
        model.DATA.parent / "applications/com.github.xournalpp.xournalpp.desktop",
    ]


def paths():
    cfg = model.CONFIG.parent
    return [
        *LINKS,
        *application_paths(),
        portal_path(),
        *firefox_profiles(),
        CURRENT,
        LAST,
        model.STATE / "source",
        model.FILE,
        model.GEN,
        model.CONFIG / "live/kitty.conf",
        model.CONFIG / "live/files.conf",
        cfg / "kitty/kitty.conf",
        cfg / "mimeapps.list",
        cfg / "zathura/zathurarc",
        cfg / "VSCodium/User/settings.json",
        cfg / "starship.toml",
        cfg / "kdeglobals",
        cfg / "qt5ct/qt5ct.conf",
        cfg / "qt6ct/qt6ct.conf",
        model.HOME / ".bashrc",
    ]


def signature(path):
    if path.is_symlink():
        return dict(link=str(path.readlink()))
    if path.is_file():
        return dict(sha=digest(path.read_bytes()), mode=path.stat().st_mode & 0o777)
    model.require(not path.exists(), f"Unexpected directory {path}")
    return {}


def capture(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    index = {}
    for n, path in enumerate(paths()):
        item = signature(path)
        if "sha" in item:
            write(folder / str(n), path.read_bytes())
        index[str(path)] = dict(before=item, id=n)
    write(folder / "index.json", json.dumps(index, indent=2))


def finish(folder, mode):
    index = json.loads((folder / "index.json").read_text())
    expected = set(map(str, paths()))
    # Earlier migration snapshots predate zdown and the player integrations.
    old = expected - set(map(str, [*ZDOWN, *application_paths()]))
    previous = old - {
        str(model.HOME / ".local/bin/zdwm-zathura"),
        str(model.DATA.parent / "applications/zdwm-zathura.desktop"),
    }
    legacy = previous - {
        str(model.CONFIG.parent / "zathura/zathurarc"),
        str(model.HOME / ".local/bin/zdwm-pdf-annotate"),
    }
    model.require(set(index) in (expected, old, previous, legacy), "Run with the original user and XDG paths")
    if mode == "seal":
        for filename, record in index.items():
            model.require("after" not in record, "Already sealed")
            record["after"] = signature(Path(filename))
        write(folder / "index.json", json.dumps(index, indent=2))
        return
    changes = []
    for filename, record in index.items():
        before, after = record["before"], record["after"]
        if before == after:
            continue
        path = Path(filename)
        current = signature(path)
        if current == before:
            continue
        model.require(
            current == after, f"Later edit retained at {path}. Review it before rollback."
        )
        if "sha" in before:
            model.require(
                signature(folder / str(record["id"]))["sha"] == before["sha"], "Damaged backup"
            )
        if "link" in before and path in (CURRENT, LAST, model.GEN):
            model.require(Path(before["link"]).is_dir(), "Original release or render missing")
        changes.append((path, record))
        print("Restore" if before else "Detach", path)
    if mode != "restore":
        return
    for path, record in changes:
        before = record["before"]
        model.require(signature(path) == record["after"], f"Concurrent edit at {path}")
        if "link" in before:
            switch(path, Path(before["link"]))
        elif "sha" in before:
            write(path, (folder / str(record["id"])).read_bytes(), before["mode"])
        else:
            path.unlink()
        model.require(signature(path) == before, f"Verification failed at {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["upgrade", "capture", "seal", "check", "restore"])
    parser.add_argument("folder", type=Path, nargs="?")
    args = parser.parse_args()
    os.umask(0o077)
    model.require(os.geteuid() != 0, "Run as the desktop user")
    folder = args.folder
    if args.mode == "upgrade":
        folder = folder or model.STATE / ("files-" + time.strftime("%Y%m%d-%H%M%S"))
        print("Rollback folder", folder, flush=True)
        with lock("installer"), lock():
            capture(folder)
        sp.run([model.ROOT / "install.sh", "--upgrade"], check=True)
        with lock("installer"), lock():
            finish(folder, "seal")
        return
    model.require(folder, "Specify the migration folder")
    with lock("installer"), lock():
        if args.mode == "capture":
            capture(folder)
        else:
            finish(folder, args.mode)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, sp.SubprocessError) as exc:
        sys.exit(str(exc))
