#!/usr/bin/env python3
"""Build Xournal++ with single-color toolbar swatches on Void Linux.

Run as your regular user, with Python 3. The private build shares the native
app's preferences. No applications, default handlers or documents are replaced.
To go back, close the private copy and open the usual Xournal++ launcher.
Source: https://github.com/xournalpp/xournalpp
"""
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

UPSTREAM = "https://github.com/xournalpp/xournalpp.git"
PREFIX = Path.home() / ".local" / "opt" / "xournalpp-solid"
BINARY = PREFIX / "bin" / "xournalpp"


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def query(*args):
    result = subprocess.run(args, text=True, errors="replace", capture_output=True)
    return (result.stdout + result.stderr).strip() if result.returncode == 0 else ""


def version():
    report = query("xournalpp", "--version") if shutil.which("xournalpp") else ""
    if not report and shutil.which("xbps-query"):
        report = query("xbps-query", "-p", "pkgver", "xournalpp")
    match = re.search(r"(?i)xournal(?:\+\+|pp)[^\n0-9]*(\d+\.\d+\.\d+)", report)
    if not match or tuple(map(int, match[1].split("."))) < (1, 3, 0):
        sys.exit("Could not identify a native Xournal++ 1.3+ release. Check xournalpp --version.")
    return match[1]


def ensure_packages(groups):
    """Resolve different Void package names. Let XBPS show its transaction."""
    if not shutil.which("xbps-query"):
        return
    missing, unknown = [], []
    for group in groups:
        choices = group.split("|")
        if any(query("xbps-query", "-p", "pkgver", p) for p in choices):
            continue
        package = next((p for p in choices if query("xbps-query", "-R", "-p", "pkgver", p)), None)
        if package:
            missing.append(package)
        else:
            unknown.append(group)
    if unknown:
        print("Not listed in the local XBPS index. CMake will check for these:", *unknown)
    if not missing:
        return
    cmd = ["sudo", "xbps-install", *missing]
    print("Build dependencies:", shlex.join(cmd))
    if not sys.stdin.isatty() or input("Review and install these with XBPS? [y/N] ").lower() not in ("y", "yes"):
        sys.exit("Stopped before installation.")
    run(*cmd)


def patch(text):
    # Keep the original action target. Pass only one color to the icon renderer.
    # Match only the known, optional secondary swatch in ColorToolItem.
    pattern = re.compile(
        r"(?P<call>\bColorIcon::newGtkImage\s*\(\s*)"
        r"(?P<base>(?:this->)?(?:namedColor\.)?getColor\(\))"
        r"(?P<style>\s*,\s*[^,;{}]+,\s*(?:true|false)\s*,\s*)"
        r"(?P<preview>(?:this->)?secondaryColor)(?P<end>\s*\))"
    )
    found = list(pattern.finditer(text))
    if len(found) != 1 or "convertColor(" not in text:
        sys.exit("Unrecognized ColorToolItem renderer. No build was installed.")
    m = found[0]
    icon = (m["call"] + m["preview"] + ".value_or(" + m["base"] + ")" +
            m["style"] + "std::nullopt" + m["end"])
    return text[:m.start()] + icon + text[m.end():]


def main():
    if os.geteuid() == 0:
        sys.exit("Run as your normal user, without sudo.")
    if os.path.lexists(PREFIX):
        sys.exit(f"Nothing overwritten. The path already exists: {PREFIX}")
    v = version()
    print("Building a private copy of Xournal++", v, "in", PREFIX, flush=True)
    if not shutil.which("git"):
        ensure_packages(["git"])
    PREFIX.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".xopp-build-", dir=PREFIX.parent) as work:
        root = Path(work)
        src, build, stage = root / "source", root / "build", root / "stage"
        run("git", "clone", "--depth", "1", "--branch", "v" + v, "--recurse-submodules",
            "--shallow-submodules", UPSTREAM, src)
        files = list((src / "src").rglob("ColorToolItem.cpp"))
        if len(files) != 1 or files[0].is_symlink():
            sys.exit("Could not uniquely locate ColorToolItem.cpp. No build was installed.")
        cpp = files[0]
        cpp.write_text(patch(cpp.read_text(encoding="utf-8")), encoding="utf-8")
        run("git", "-C", src, "diff", "--check")
        diff = query("git", "-C", src, "diff", "--no-ext-diff", "--", cpp)
        if not diff:
            sys.exit("Could not verify the toolbar change.")
        print(diff, flush=True)
        ensure_packages([
            "cmake", "ninja|samurai", "gcc", "make", "pkg-config|pkgconf", "gettext", "help2man",
            "gtk+3-devel|gtk3-devel", "poppler-glib-devel|libpoppler-glib-devel|poppler-devel",
            "libxml2-devel", "libzip-devel", "librsvg-devel|librsvg2-devel", "zlib-devel",
            "portaudio-devel|portaudio19-devel", "portaudio-cpp-devel", "libsndfile-devel", "gtksourceview4-devel",
            "lua54-devel|lua5.4-devel|lua53-devel|lua5.3-devel|lua-devel", "qpdf-devel|libqpdf-devel",
            "libXi-devel", "libXext-devel",
        ])
        options = []
        if shutil.which("pkg-config"):
            for option, modules in [
                ("AUDIO", ["portaudiocpp", "sndfile"]),
                ("GTK_SOURCEVIEW", ["gtksourceview-4"]),
            ]:
                if subprocess.run(["pkg-config", "--exists", *modules]).returncode:
                    print("Unavailable build support:", option, flush=True)
                    if not sys.stdin.isatty() or input(
                            f"Build the private copy without {option}? [y/N] ").lower() not in ("y", "yes"):
                        sys.exit("Stopped before building.")
                    options.append(f"-DENABLE_{option}=OFF")
        run("cmake", "-S", src, "-B", build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", *options,
            "-DCMAKE_INSTALL_PREFIX=" + str(PREFIX), "-DENABLE_GTEST=OFF", "-DENABLE_CPPTRACE=OFF")
        run("cmake", "--build", build, "--parallel", "3")
        run("cmake", "--install", build, env=dict(os.environ, DESTDIR=str(stage)))
        ready = stage / PREFIX.relative_to("/")
        exe = ready / "bin" / "xournalpp"
        if not os.access(exe, os.X_OK) or not (ready / "share").is_dir():
            sys.exit("Incomplete staged installation. No build was installed.")
        smoke = dict(os.environ, XDG_CONFIG_HOME=str(root / "config"),
                     XDG_CACHE_HOME=str(root / "cache"), XDG_DATA_HOME=str(root / "data"))
        run(exe, "--version", env=smoke)
        (ready / "toolbar.patch").write_text(diff + "\n", encoding="utf-8")
        if os.path.lexists(PREFIX):
            sys.exit(f"Another copy appeared at {PREFIX}. Nothing overwritten.")
        ready.rename(PREFIX)
    print("Close Xournal++ normally, then start the private copy with:")
    print(shlex.quote(str(BINARY)))


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError, EOFError) as exc:
        sys.exit(f"Build stopped: {exc}")
    except KeyboardInterrupt:
        sys.exit("Cancelled.")
