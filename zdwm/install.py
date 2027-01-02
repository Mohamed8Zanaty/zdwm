"""Install only user-owned symlinks to verified, immutable builds."""

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from .model import DATA, HOME, ROOT, STATE, THEMES, load, require

modules = DATA / "python"
if modules.is_dir():
    sys.path.append(str(modules))
    os.environ["PYTHONPATH"] = os.pathsep.join(
        filter(None, [os.getenv("PYTHONPATH"), str(modules)])
    )
CURRENT = DATA / "current"
LAST = DATA / "previous"
RELEASES = DATA / "releases"
SESSION = Path("/usr/share/xsessions/zdwm.desktop")
ENTRY = ROOT / "assets/zdwm.desktop"
RECEIPT = STATE / "session-entry"
CLI = HOME / ".local/bin/zdwm"
GUI = DATA.parent / "applications/zdwm-control-center.desktop"
LINKS = {
    CLI.with_name("zdwm-xournal"): CURRENT / "scripts/zdwm-xournal.sh",
    # Retire the v2.2 launcher on upgrade and restore it only on rollback.
    CLI.with_name("zdwm-pdf-annotate"): CURRENT / "bin/zdwm-pdf-annotate",
    CLI.with_name("zdwm-zathura"): CURRENT / "bin/zdwm-zathura",
    GUI.with_name("zdwm-zathura.desktop"): CURRENT / "assets/zdwm-zathura.desktop",
    CLI: CURRENT / "bin/zdwm",
    CLI.with_name("zdwm-files"): CURRENT / "bin/zdwm-files",
    GUI.with_name("zdwm-files.desktop"): CURRENT / "assets/zdwm-files.desktop",
    GUI.with_name("yazi.desktop"): CURRENT / "assets/yazi.desktop",
    DATA.parent / "dbus-1/services/org.freedesktop.FileManager1.service": CURRENT
    / "assets/org.freedesktop.FileManager1.service",
    DATA.parent / "xdg-desktop-portal/portals/zdwm.portal": CURRENT / "assets/zdwm.portal",
    DATA.parent / "dbus-1/services/org.freedesktop.impl.portal.desktop.zdwm.service": CURRENT
    / "assets/org.freedesktop.impl.portal.desktop.zdwm.service",
    GUI: CURRENT / "assets/zdwm-control-center.desktop",
    DATA.parent / "icons/hicolor/scalable/apps/zdwm.svg": CURRENT / "assets/zdwm.svg",
    DATA.parent / "xsessions/zdwm.desktop": CURRENT / "assets/zdwm.desktop",
}
HEADER = {
    "pango-1.0/pango/pangoxft.h": "pango-devel",
    "X11/Xlib.h": "libX11-devel",
    "X11/Xft/Xft.h": "libXft-devel",
    "X11/extensions/Xinerama.h": "libXinerama-devel",
    "X11/extensions/XInput2.h": "libXi-devel",
    "X11/extensions/Xrender.h": "libXrender-devel",
    "X11/extensions/shape.h": "libXext-devel",
    "fontconfig/fontconfig.h": "fontconfig-devel",
    "freetype2/ft2build.h": "freetype-devel",
}


def dependencies(mode, gui):
    # Import command maps without requiring a TOML writer on fresh machines.
    from .dependencies import OPTIONAL, REQUIRED
    from .pdf_config import backend_packages

    missing = {p for h, p in HEADER.items() if not (Path("/usr/include") / h).exists()}
    missing.update(pkg for cmd, pkg in REQUIRED.items() if not shutil.which(cmd))
    from . import mpv_config, pdf_build

    missing.update(mpv_config.dependencies())
    missing.update(backend_packages())
    missing.update(pdf_build.dependencies())
    for module, package in (("cairo", "python3-cairo"), ("pikepdf", "python3-pikepdf")):
        if not importlib.util.find_spec(module):
            missing.add(package)
    for typelib, package in (("Gtk-4.0", "gtk4"), ("Poppler-0.18", "poppler-glib")):
        if not Path(f"/usr/lib/girepository-1.0/{typelib}.typelib").is_file():
            missing.add(package)
    if not Path("/usr/include/stdlib.h").is_file():
        missing.add("base-devel")
    if not importlib.util.find_spec("libarchive"):
        missing.add("python3-libarchive-c")
    if not importlib.util.find_spec("gi"):
        missing.add("python3-gobject")
    if not importlib.util.find_spec("tomli_w"):
        missing.add("python3-tomli-w")
    if gui:
        try:
            from PySide6.QtWidgets import QApplication
        except ImportError:
            missing.add("python3-pyside6-widgets")
        else:
            del QApplication
    extras = {pkg for cmd, pkg in OPTIONAL.items() if not shutil.which(cmd)}
    if not importlib.util.find_spec("gi"):
        extras.add("python3-gobject")
    if mode == "full":
        from .typography import ALTERNATIVE, NERD, PRIMARY, installed

        if not installed().intersection((PRIMARY, NERD)) and not sp.call(
            ["xbps-query", "-R", "-p", "pkgver", "font-jetbrains-mono"],
            stdout=sp.DEVNULL,
            stderr=sp.DEVNULL,
        ):
            extras.add("font-jetbrains-mono")
        if ALTERNATIVE not in installed():
            extras.add("font-firacode")
        extras.update(
            name
            for name in ("nerd-fonts-symbols-ttf", "papirus-icon-theme")
            if sp.call(
                ["xbps-query", "-p", "pkgver", name],
                stdout=sp.DEVNULL,
                stderr=sp.DEVNULL,
            )
        )
    return missing, extras


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(root):
    return {
        str(p.relative_to(root)): sha(p)
        for p in sorted(root.rglob("*"))
        if p.is_file() and p != root / "manifest.json"
    }


def verify(root):
    require(
        not RELEASES.is_symlink()
        and root.parent == RELEASES
        and not root.is_symlink()
        and root.is_dir()
        and len(root.name) == 20,
        "Invalid release",
    )
    data = (root / "manifest.json").read_bytes()
    require(
        hashlib.sha256(data).hexdigest()[:20] == root.name
        and json.loads(data) == manifest(root)
        and not any(p.is_symlink() for p in root.rglob("*")),
        "Modified release retained at " + str(root),
    )


def build(folder, gui):
    for directory in (
        "zdwm",
        "themes",
        "bin",
        "assets",
        "scripts",
        "dwm",
        "config",
        "wallpapers",
    ):
        source = ROOT / directory
        for f in source.rglob("*"):
            if (
                f.is_symlink()
                or not f.is_file()
                or f.suffix in (".o", ".pyc", ".bak", ".png")
                or f.name
                in (
                    "dwm",
                    "bindings.h",
                    "start-dwm.sh",
                    "preview-session.sh",
                    "test-dwm.sh",
                )
            ):
                continue
            if directory == "wallpapers" and (f.suffix != ".svg" or f.stem not in THEMES):
                continue
            if f.suffix not in {
                ".jsonc",
                ".py",
                ".sh",
                ".c",
                ".h",
                ".mk",
                ".toml",
                ".lua",
                ".conf",
                ".svg",
                ".desktop",
                ".service",
                ".portal",
                ".css",
                ".rasi",
            } and f.name not in ("Makefile", "LICENSE", "zdwm", "zdwm-files", "zdwm-zathura"):
                continue
            if (
                directory == "config"
                and f.relative_to(source).parts[0] not in ("kitty", "yazi", "picker", "mpv")
                and f.name
                not in (
                    "config.jsonc",
                    "gtk.css",
                    "emerald.rasi",
                )
            ):
                continue
            dest = folder / f.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dest)
            if f.suffix in (".py", ".sh") and directory == "scripts" or directory == "bin":
                dest.chmod(0o755)
            if f.suffix == ".py":
                compile(dest.read_bytes(), str(dest), "exec")
            if f.suffix == ".sh":
                sp.run(["bash", "-n", dest], check=True)
    if platform.freedesktop_os_release().get("ID") == "void":
        from . import pdf_build

        pdf_build.build(folder)
    else:
        print("Desktop-only build outside Void. Native PDF build requires Void Linux.")
    # D-Bus activation can precede the desktop's PATH setup.
    service = "org.freedesktop.impl.portal.desktop.zdwm"
    (folder / "assets" / (service + ".service")).write_text(
        f"[D-BUS Service]\nName={service}\nExec={shlex.quote(str(CLI))} picker serve\n"
    )
    if (ROOT / "LICENSE").is_file():
        shutil.copyfile(ROOT / "LICENSE", folder / "LICENSE")
    sp.run(["make", "-s", "-C", folder / "dwm"], check=True)
    for f in (folder / "dwm").glob("*.o"):
        f.unlink()
    (folder / "dwm/bindings.h").unlink()
    require((folder / "dwm/dwm").read_bytes().startswith(b"\x7fELF"), "Failed to build dwm")
    sp.run([folder / "bin/zdwm", "version"], check=True)
    if gui:
        sp.run([sys.executable, "-B", "-c", "import zdwm.gui"], cwd=folder, check=True)
    (folder / "variant").write_text("widgets" if gui else "minimal")
    data = json.dumps(manifest(folder), sort_keys=True).encode()
    (folder / "manifest.json").write_bytes(data)
    return hashlib.sha256(data).hexdigest()[:20]


def safe_links():
    for p, target in LINKS.items():
        if p.is_symlink():
            require(p.readlink() == target, "Foreign link left untouched: " + str(p))
        else:
            require(not p.exists(), "Existing file left untouched: " + str(p))
    for link in (CURRENT, LAST):
        if link.is_symlink():
            verify(link.readlink())
        else:
            require(not link.exists(), "Unexpected path " + str(link))


def publish(folder):
    from .store import switch, write

    verify(folder)
    old = CURRENT.readlink() if CURRENT.is_symlink() else None
    previous = LAST.readlink() if LAST.is_symlink() else None
    gui = (folder / "variant").read_text() == "widgets"
    original = {p: p.readlink() for p in LINKS if p.is_symlink()}
    try:
        if old and old != folder:
            switch(LAST, old)
        switch(CURRENT, folder)
        for p, target in LINKS.items():
            if (p == GUI and not gui) or not target.exists():
                if p in original:
                    p.unlink()
            elif not p.is_symlink():
                p.parent.mkdir(parents=True, exist_ok=True)
                p.symlink_to(target)
        require(CLI.is_file() and os.access(CLI, os.X_OK), "CLI verification failed")
        # Generate from the installed tree so wallpapers and wrappers survive checkout moves.
        sp.run(
            [
                sys.executable,
                "-B",
                "-c",
                "import sys;from pathlib import Path;from zdwm.store import initialize;initialize(Path(sys.argv[1]))",
                str(ROOT),
            ],
            cwd=folder,
            check=True,
        )
        write(STATE / "source", str(ROOT))
    except BaseException:
        for p, target in {**LINKS, CURRENT: folder, LAST: old}.items():
            prior = original.get(p, old if p == CURRENT else previous if p == LAST else None)
            if prior:
                switch(p, prior)
            elif p.is_symlink() and p.readlink() == target:
                p.unlink()
        raise


def uninstall(dry):
    safe_links()
    require(not os.environ.get("ZDWM_SOCKET"), "Uninstall from another session")
    from .store import restore_apps

    restore_apps(dry)
    owned = []
    for p in RELEASES.glob("*"):
        try:
            verify(p)
        except (ValueError, OSError):
            print("Keeping unverified directory", p)
            continue
        owned.append(p)
    for p in (*LINKS, CURRENT, LAST):
        if p.is_symlink():
            print("Remove symlink", p)
            if not dry:
                p.unlink()
    for root in owned:
        print("Remove verified build", root)
        if dry:
            continue
        for path in sorted(root.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        root.rmdir()
    print("Preferences, snapshots and packages are retained.")


def session_entry(remove, dry):
    if SESSION.is_symlink() or SESSION.exists():
        require(
            not SESSION.is_symlink() and SESSION.read_bytes() == ENTRY.read_bytes(),
            "Existing system entry left untouched",
        )
        if not remove:
            return
        require(
            RECEIPT.is_file() and not RECEIPT.is_symlink() and RECEIPT.read_text() == sha(SESSION),
            "No receipt for this shared session entry. Leaving it in place.",
        )
        args = ["sudo", "unlink", str(SESSION)]
    elif remove:
        return
    else:
        args = ["sudo", "install", "-D", "-m", "0644", str(ENTRY), str(SESSION)]
    print(*args, flush=True)
    if not dry:
        from .store import write

        sp.run(args, check=True)
        if remove:
            RECEIPT.unlink()
        else:
            write(RECEIPT, sha(ENTRY))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    for key in ("minimal", "full", "upgrade", "rollback", "uninstall"):
        group.add_argument("--" + key, action="store_true")
    parser.add_argument("--with-control-center", action="store_true")
    parser.add_argument(
        "--build-only",
        action="store_true",
        help="Verify a clean build in a temporary directory",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--session-entry",
        action="store_true",
        help="Add or remove the shared display manager entry via sudo",
    )
    parser.add_argument(
        "--packages",
        action="store_true",
        help="Offer missing dependencies via interactive XBPS",
    )
    args = parser.parse_args()
    require(os.geteuid() != 0, "Install as a regular user")
    os.umask(0o077)
    if args.build_only:
        with tempfile.TemporaryDirectory() as tmp:
            build(Path(tmp) / "build", False)
            print("Isolated build passed.")
        return
    if args.uninstall:
        if args.dry_run:
            uninstall(True)
        else:
            from .store import lock

            with lock("installer"), lock("active", wait=False):
                uninstall(False)
        if args.session_entry:
            session_entry(True, args.dry_run)
        return
    require(
        platform.freedesktop_os_release()["ID"] == "void" and shutil.which("xbps-query"),
        "Void Linux and XBPS required",
    )
    mode = "minimal" if args.minimal else "full" if args.full else "standard"
    gui = args.with_control_center or not args.minimal
    if args.rollback and (LAST / "variant").exists():
        gui = (LAST / "variant").read_text() == "widgets"
    if args.upgrade and (CURRENT / "variant").exists():
        gui = (CURRENT / "variant").read_text() == "widgets"
    print("Void Linux", platform.machine(), mode, "·", CLI, flush=True)
    safe_links()
    missing, extras = (set(), set()) if args.rollback else dependencies(mode, gui)
    print("Missing required packages", *sorted(missing or {"none"}))
    print("PDF reader · Zathura with one PDF backend and native GTK 4 annotations")
    print("Optional integrations", *sorted(extras or {"complete"}))
    want = missing | (extras if args.full else set())
    if args.dry_run:
        if args.session_entry:
            session_entry(False, True)
        print("No changes. Control Center", gui)
        return
    if want and (
        args.packages
        or sys.stdin.isatty()
        and input("Review missing packages with XBPS? [y/N] ").lower() == "y"
    ):
        available = [
            name
            for name in sorted(want)
            if sp.call(["xbps-query", "-R", "-p", "pkgver", name], stdout=sp.DEVNULL) == 0
        ]
        if available:
            sp.run(["sudo", "xbps-install", *available], check=True)
        missing, _ = dependencies(mode, gui)
    require(not missing, "Install required packages via ./install.sh --packages")
    sp.run([sys.executable, "-B", "-c", "import zdwm.pdf_document"], cwd=ROOT, check=True)
    from .store import lock

    with lock("installer"):
        safe_links()
        if args.rollback:
            require(LAST.is_symlink(), "No earlier build")
            publish(LAST.readlink())
        else:
            load()
            from . import mpv_config

            mpv_config.install_thumbfast()
            from . import xournal_config
            xournal_config.install()
            RELEASES.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=RELEASES) as tmp:
                stage = Path(tmp) / "build"
                release = RELEASES / build(stage, gui)
                if not release.exists():
                    os.replace(stage, release)
                publish(release)
    shared = args.session_entry or (
        sys.stdin.isatty()
        and not SESSION.exists()
        and input("Add the system X11 session entry with sudo? [y/N] ").lower() == "y"
    )
    if shared:
        session_entry(False, False)
    print(
        "Ready. Run zdwm session from startx or select zdwm at the next login with --session-entry."
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sp.SubprocessError, ImportError) as e:
        sys.exit(f"zdwm installer: {e}")
