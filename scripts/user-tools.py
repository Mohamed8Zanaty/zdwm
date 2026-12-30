#!/usr/bin/env python3
"""Install signed Void packages privately when root is unavailable. No system writes."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess as sp
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zdwm.model import DATA, HOME, require  # noqa: E402

TOOLS = DATA / "tools"
PACKAGES = "kitty poppler resvg fd ripgrep fzf zoxide dragon python3-libarchive-c".split()
BINS = "kitty kitten pdftoppm pdftotext pdfinfo fd rg fzf zoxide resvg dragon-drop".split()


def links(prefix):
    for name in BINS:
        yield HOME / ".local/bin" / name, prefix / "bin" / name
    for path in ("applications/kitty.desktop", "icons/hicolor/scalable/apps/kitty.svg"):
        yield DATA.parent / path, prefix / "share" / path
    yield HOME / ".terminfo/x/xterm-kitty", prefix / "share/terminfo/x/xterm-kitty"
    yield (
        DATA / "python/libarchive",
        prefix
        / f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages/libarchive",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--unlink",
        action="store_true",
        help="Detach just the managed symlinks. Keep the package tree.",
    )
    parser.add_argument("--cache", type=Path, help="Existing XBPS package cache")
    args = parser.parse_args()
    require(os.getuid() != 0, "Run without sudo")
    os.umask(0o077)
    if args.unlink:
        for path, target in links(TOOLS / "current"):
            if path.is_symlink() and path.readlink() == target:
                path.unlink()
        return
    require(not TOOLS.is_symlink(), "Unexpected tools directory")
    TOOLS.mkdir(mode=0o700, parents=True, exist_ok=True)
    current = TOOLS / "current"
    require(
        not current.exists() or current.is_symlink() and current.readlink().parent == TOOLS,
        "Foreign tools link",
    )
    for path, target in links(current):
        if path.is_symlink() or path.exists():
            require(
                path.is_symlink() and path.readlink() == target,
                "Existing path retained: " + str(path),
            )
    # A temporary copy of the package database lets XBPS resolve the installed
    # host libraries. Only new packages are unpacked. Discard the database copy.
    with tempfile.TemporaryDirectory(dir=TOOLS) as tmp:
        root = Path(tmp)
        shutil.copytree("/var/db/xbps", root / "var/db/xbps", symlinks=True)
        for folder in ("etc/xbps.d", "usr/share/xbps.d"):
            if Path("/" + folder).is_dir():
                shutil.copytree("/" + folder, root / folder, symlinks=True)
        cmd = ["xbps-install", "-r", root, "-U"]
        if args.cache:
            cmd += ["-c", args.cache.resolve()]
        plan = sp.check_output([*cmd, "-n", *PACKAGES], text=True)
        print(plan, flush=True)
        rows = [line.split() for line in plan.splitlines() if line]
        allowed = set(PACKAGES + ["kitty-kitten", "kitty-terminfo", "kitty-shell-integration"])
        require(
            all(row[1] == "install" and row[0].rsplit("-", 1)[0] in allowed for row in rows),
            "Review changed dependencies. Use a normal XBPS installation.",
        )
        require(
            {row[0].rsplit("-", 1)[0] for row in rows} == allowed,
            "This fallback requires the matching package set. Use ./install.sh --packages for mixed systems.",
        )
        sp.run([*cmd, "-y", *PACKAGES], check=True)
        prefix = root / "usr"
        for _, target in links(prefix):
            require(target.exists(), "Missing " + str(target))
        sp.run([prefix / "bin/kitty", "--version"], check=True)
        dest = TOOLS / hashlib.sha256(plan.encode()).hexdigest()[:16]
        if not dest.exists():
            (prefix / "packages.json").write_text(json.dumps(rows, indent=2))
            prefix.rename(dest)
        temp = root / "next"
        temp.symlink_to(dest)
        os.replace(temp, current)
        for path, target in links(current):
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.is_symlink():
                path.symlink_to(target)
        print("Installed", dest)


if __name__ == "__main__":
    main()
