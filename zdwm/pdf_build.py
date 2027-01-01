"""Build only the private, patched Zathura target. Never install over XBPS."""

import hashlib
import os
import platform
import shutil
import subprocess as sp
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

from .model import DATA, ROOT, require

VERSION = "2026.12.22"
ARCHIVE = f"zathura-{VERSION}.tar.xz"
URL = "https://pwmt.org/projects/zathura/download/" + ARCHIVE
# Void srcpkgs/zathura/template, revision 1
SHA256 = "9bf287fb0ebd79f6dd1cd370612f6ab12a429acae1c351044547aeec781ba705"
PATCH = ROOT / "patches/zathura" / VERSION
MODULES = {
    "girara >= 2026.07.07": "girara-devel",
    "gtk4 >= 4.18": "gtk4-devel",
    "glib-2.0 >= 2.84": "libglib-devel",
    "json-glib-1.0": "json-glib-devel",
    "libmagic": "file-devel",
    "libxxhash": "xxHash-devel",
    "sqlite3": "sqlite-devel",
    "python3-embed >= 3.12": "python3-devel",
    "py3cairo": "python3-cairo-devel",
    "pygobject-3.0": "python3-gobject-devel",
    "synctex": "texlive-devel",
}
TOOLS = {
    "patch": "patch",
    "tar": "tar",
    "xz": "xz",
    "meson": "meson",
    "ninja": "ninja",
    "glib-compile-resources": "glib-devel",
    "msgfmt": "gettext",
}


def fingerprint():
    digest = hashlib.sha256((SHA256 + sys.implementation.cache_tag + platform.machine()).encode())
    for path in (Path(__file__), PATCH / "native.patch", PATCH / "zdwm.c", PATCH / "zdwm.h"):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def reusable():
    from .install import CURRENT, verify

    key = CURRENT / "libexec/reader-build"
    if key.is_file() and key.read_text() == fingerprint():
        verify(CURRENT.readlink())
        probe = sp.run([CURRENT / "bin/zdwm-zathura", "--version"], capture_output=True)
        return not probe.returncode and b"(plugin) pdf-" in probe.stdout + probe.stderr
    return False


def dependencies():
    if reusable():
        return set()
    missing = {pkg for tool, pkg in TOOLS.items() if not shutil.which(tool)}
    for module, pkg in MODULES.items():
        if not shutil.which("pkg-config") or sp.call(["pkg-config", "--exists", module]):
            missing.add(pkg)
    return missing


def archive():
    from .store import write

    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "zdwm" / ARCHIVE
    path = Path(os.environ.get("ZDWM_ZATHURA_SOURCE", cache))
    if path.exists() or "ZDWM_ZATHURA_SOURCE" in os.environ:
        data = path.read_bytes()
    else:
        print("Fetching Zathura", VERSION, flush=True)
        with urlopen(URL, timeout=60) as reply:
            data = reply.read(4 * 1024 * 1024)
    require(
        hashlib.sha256(data).hexdigest() == SHA256,
        "Invalid Zathura source checksum at " + str(path),
    )
    if not path.exists():
        write(path, data)
    return data


def build(folder):
    dest = folder / "libexec"
    if reusable():
        shutil.copytree(DATA / "current/libexec", dest)
    else:
        dest.mkdir()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = tmp / f"zathura-{VERSION}"
            sp.run(["tar", "-xJf", "-"], input=archive(), cwd=tmp, check=True)
            sp.run(
                ["patch", "--batch", "--fuzz=0", "-p1", "-i", PATCH / "native.patch"],
                cwd=src,
                check=True,
            )
            for filename in ("zdwm.c", "zdwm.h"):
                shutil.copyfile(PATCH / filename, src / "zathura" / filename)
            shutil.copyfile(src / "LICENSE", dest / "Zathura.LICENSE")
            sp.run(
                [
                    "meson",
                    "setup",
                    "build",
                    src,
                    "--prefix=/usr",
                    "--libdir=lib",
                    "--buildtype=release",
                    "--wrap-mode=nodownload",
                    "-Dsynctex=enabled",
                    "-Dmanpages=disabled",
                    "-Dtests-x11=disabled",
                    "-Dtests-wayland=disabled",
                    "-Dshell-completions=disabled",
                    "-Dconvert-icon=disabled",
                ],
                cwd=tmp,
                check=True,
            )
            sp.run(["ninja", "-j4", "-C", "build", "zathura"], cwd=tmp, check=True)
            sp.run(
                [
                    "meson",
                    "install",
                    "-C",
                    "build",
                    "--no-rebuild",
                    "--tags",
                    "zdwm-reader",
                    "--destdir",
                    tmp / "stage",
                ],
                cwd=tmp,
                check=True,
            )
            shutil.copy2(tmp / "stage/usr/bin/zathura", dest / "zathura")
            (dest / "reader-build").write_text(fingerprint())
    result = sp.run([folder / "bin/zdwm-zathura", "--version"], capture_output=True, check=True)
    version = result.stdout + result.stderr
    require(
        b"(zdwm native)" in version and version.count(b"(plugin) pdf-") == 1,
        "Expected one compatible Zathura PDF backend",
    )
    print("Native Zathura and PDF backend verified.")
