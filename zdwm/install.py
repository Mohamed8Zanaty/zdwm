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
# Keep the historical display manager ID so saved session selections survive.
SESSION = Path("/usr/share/xsessions/zanaty-dwm.desktop")
DUPLICATE = SESSION.with_name("zdwm.desktop")
LOCAL_SESSION = DATA.parent / "xsessions/zdwm.desktop"
OLD_SESSION_HASH = "60d5689c4f145d84e37c03b1f928c6d2a04864610050e758b3b3ec2fbb1bc2f2"
ENTRY = ROOT / "assets/zdwm.desktop"
RECEIPT = STATE / "session-entry"
CLI = HOME / ".local/bin/zdwm"
GUI = DATA.parent / "applications/zdwm-control-center.desktop"
ZDOWN = {
    CLI.with_name("zdown"): Path("bin/zdown"),
    GUI.with_name("zdown.desktop"): Path("assets/zdown.desktop"),
    DATA.parent / "icons/hicolor/scalable/apps/zdown.svg": Path("assets/zdown.svg"),
}
STANDALONE = DATA.parent / "zdown/standalone"
LINKS = {
    **{p: CURRENT / rel for p, rel in ZDOWN.items()},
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


def cargo():
    return shutil.which(os.getenv("CARGO") or "cargo")


def status_build_dependencies():
    packages = set()
    if not cargo():
        packages.add("cargo")
    if shutil.which("pkg-config") and sp.call(["pkg-config", "--exists", "gio-2.0"]):
        packages.add("libglib-devel")
    if not Path("/usr/include/X11/extensions/Xrandr.h").exists():
        packages.add("libXrandr-devel")
    return packages


def zdown_dependencies():
    commands = {
        "yt-dlp": "yt-dlp", "curl": "curl", "ffmpeg": "ffmpeg6", "ffprobe": "ffmpeg6",
        "notify-send": "libnotify", "pkg-config": "pkg-config", "cc": "gcc",
        "mpv": "mpv", "kitty": "kitty", "yazi": "yazi",
    }
    missing = {pkg for cmd, pkg in commands.items() if not shutil.which(cmd)}
    if not cargo():
        missing.add("cargo")
    if not any(map(shutil.which, ("qjs", "qjs-qjs", "qjs-ng"))):
        missing.add("quickjs")
    if not Path("/usr/include/gtk-4.0/gtk/gtk.h").exists():
        missing.add("gtk4-devel")
    if not Path("/usr/include/X11/Xlib.h").exists():
        missing.add("libX11-devel")
    return missing


def rust_binary(name):
    project = ROOT / name
    target = Path(os.getenv("CARGO_TARGET_DIR") or project / "target").absolute()
    require(cargo(), "Cargo required for " + name)
    sp.run([cargo(), "build", "--quiet", "--release", "--locked", "--target-dir", target],
           cwd=project, check=True)
    return target / "release" / name


def build_zdown(folder):
    binary = rust_binary("zdown")
    for rel in ZDOWN.values():
        src = binary if rel.name == "zdown" else ROOT / rel
        dest = folder / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and sha(src) == sha(dest):
            continue
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            staged = Path(tmp) / rel.name
            shutil.copyfile(src, staged)
            staged.chmod(0o755 if rel.name == "zdown" else 0o644)
            os.replace(staged, dest)


def refresh_zdown_icon():
    theme = DATA.parent / "icons/hicolor"
    if (theme / "icon-theme.cache").is_file() and shutil.which("gtk-update-icon-cache"):
        sp.run(["gtk-update-icon-cache", "-q", "-f", "-t", theme], check=False)


def install_zdown():
    from .store import switch

    for p, rel in ZDOWN.items():
        require(not (p.exists() or p.is_symlink()) or
                (p.is_symlink() and p.readlink() in (STANDALONE / rel, CURRENT / rel)),
                "Existing file left untouched: " + str(p))
    build_zdown(STANDALONE)
    for p, rel in ZDOWN.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.is_symlink() or p.readlink() != STANDALONE / rel:
            switch(p, STANDALONE / rel)
    refresh_zdown_icon()


def dependencies(mode, gui):
    # Import command maps without requiring a TOML writer on fresh machines.
    from .dependencies import OPTIONAL, REQUIRED
    from .pdf_config import backend_packages

    missing = {p for h, p in HEADER.items() if not (Path("/usr/include") / h).exists()}
    missing.update(pkg for cmd, pkg in REQUIRED.items() if not shutil.which(cmd))
    from . import mpv_config, pdf_build, xournal_config

    missing.update(status_build_dependencies())
    missing.update(xournal_config.dependencies())
    missing.update(zdown_dependencies())
    missing.update(mpv_config.dependencies())
    missing.update(backend_packages())
    missing.update(pdf_build.dependencies())
    for module, package in (("cairo", "python3-cairo"), ("pikepdf", "python3-pikepdf")):
        if not importlib.util.find_spec(module):
            missing.add(package)
    for typelib, package in (("Gtk-4.0", "gtk4"), ("Poppler-0.18", "poppler-glib")):
        if not Path(f"/usr/lib/girepository-1.0/{typelib}.typelib").is_file():
            missing.add(package)
    if not Path("/usr/include/stdlib.h").is_file() or not shutil.which("g++"):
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


def build_status_backend(folder):
    staged = folder / "bin/zdwmd"
    shutil.copy2(rust_binary("zdwmd"), staged)
    sp.run([staged, "--self-test"], timeout=5, check=True)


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
    (folder / "assets/zdwm.desktop").write_bytes(session_content())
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
    build_zdown(folder)
    build_status_backend(folder)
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
            if p in ZDOWN and p.readlink() == STANDALONE / ZDOWN[p]:
                continue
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
            elif p in ZDOWN and p.is_symlink() and p.readlink() != target:
                switch(p, target)
            elif not p.is_symlink():
                p.parent.mkdir(parents=True, exist_ok=True)
                p.symlink_to(target)
        refresh_zdown_icon()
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
        retire_local_session()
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
    if not dry:
        retire_local_session()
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


def session_content():
    # Desktop Exec is not a shell command. Quote one argument only when required.
    path = str(CLI)
    require(not any(c in path for c in "\n\r\t"), "Invalid session launcher path")
    if any(c in path for c in " \"'\\><~|&;$*`?#()"):
        quoted = "".join(("\\" if c in '"$`\\' else "") + c for c in path)
        path = '"' + quoted.replace("\\", "\\\\") + '"'
    command = "Exec=" + path.replace("%", "%%") + " session"
    return ENTRY.read_text().replace("Exec=zdwm session", command).encode()


def retire_local_session():
    # Older builds exposed the same asset through a second discovery directory.
    if LOCAL_SESSION.is_symlink() and LOCAL_SESSION.readlink() == CURRENT / "assets/zdwm.desktop":
        LOCAL_SESSION.unlink()


def session_entry(remove, dry):
    from .store import write

    content = session_content()
    original = content.replace(b"Name=zdwm\n", b"Name=Zanaty DWM\n")
    original += b"DesktopNames=dwm;\n"
    existing = {}
    for path in (SESSION, DUPLICATE):
        require(not path.is_symlink(), "Refusing session symlink: " + str(path))
        if path.exists():
            require(path.is_file(), "Unexpected session entry: " + str(path))
            data = path.read_bytes()
            if path == SESSION:
                known = data in (content, original)
            else:
                known = hashlib.sha256(data).hexdigest() == OLD_SESSION_HASH
            require(known, "Existing system entry left untouched: " + str(path))
            existing[path] = data

    if remove:
        if not existing:
            return
        require(
            len(existing) == 1
            and not RECEIPT.is_symlink()
            and RECEIPT.is_file()
            and RECEIPT.read_text() == sha(next(iter(existing))),
            "No matching receipt for this shared session entry. Leaving it in place.",
        )
    elif existing == {SESSION: content}:
        return

    install = not remove and existing.get(SESSION) != content
    delete = [p for p in existing if remove or p == DUPLICATE]
    if install:
        print("Install", SESSION, "for", CLI)
    for path in delete:
        print("Remove", path)
    if dry:
        return

    with tempfile.TemporaryDirectory() as folder:
        staged = Path(folder) / SESSION.name
        if install:
            require(CLI.is_file() and os.access(CLI, os.X_OK), "Missing session launcher")
            staged.write_bytes(content)
            if shutil.which("desktop-file-validate"):
                sp.run(["desktop-file-validate", staged], check=True)
        if existing:
            STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
            backup = Path(tempfile.mkdtemp(prefix="xsessions-", dir=STATE))
            for path, data in existing.items():
                write(backup / path.name, data)
                require((backup / path.name).read_bytes() == data, "Session backup failed")
            print("Backed up session entries in", backup, flush=True)
        if install:
            sp.run(["sudo", "install", "-D", "-m", "0644", staged, SESSION], check=True)
        if not remove:
            require(SESSION.read_bytes() == content, "Session entry verification failed")
            write(RECEIPT, sha(SESSION))
        for path in delete:
            require(
                not path.is_symlink() and path.read_bytes() == existing[path],
                "Session entry changed. Leaving it in place.",
            )
            sp.run(["sudo", "unlink", path], check=True)
        if remove:
            RECEIPT.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    for key in ("minimal", "full", "upgrade", "rollback", "uninstall", "zdown-only"):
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
    if args.zdown_only:
        missing = zdown_dependencies()
        if args.dry_run:
            print("zdown missing packages", *sorted(missing or {"none"}))
            return
        if missing and args.packages:
            available = [p for p in sorted(missing) if not sp.call(
                ["xbps-query", "-R", "-p", "pkgver", p], stdout=sp.DEVNULL)]
            if available:
                sp.run(["sudo", "xbps-install", *available], check=True)
            missing = zdown_dependencies()
        require(not missing, "zdown requires " + ", ".join(sorted(missing)))
        from .store import lock

        with lock("installer"):
            install_zdown()
        return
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
        and (not SESSION.exists() or DUPLICATE.exists())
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
