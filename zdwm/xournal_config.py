"""Build the private Xournal++ toolbar variant and preserve custom launchers."""

import os
import re
import subprocess
import sys
from pathlib import Path

PREFIX = Path.home() / ".local/opt/xournalpp-solid"
BINARY = PREFIX / "bin/xournalpp"
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/xournal-solid.py"


def dependencies():
    if BINARY.is_file() and os.access(BINARY, os.X_OK):
        return set()
    packages = set("""git cmake ninja gcc make pkg-config gettext help2man
        gtk+3-devel poppler-glib-devel libxml2-devel libzip-devel librsvg-devel
        zlib-devel portaudio-devel portaudio-cpp-devel libsndfile-devel
        gtksourceview4-devel lua54-devel libqpdf-devel libXi-devel libXext-devel""".split())
    installed = subprocess.check_output(["xbps-query", "-l"], text=True)
    return packages - {line.split()[1].rsplit("-", 1)[0] for line in installed.splitlines()
                       if line.startswith("ii ")}


def install():
    if not BINARY.is_file():
        if os.path.lexists(PREFIX):
            raise ValueError(f"Existing incomplete Xournal++ installation retained at {PREFIX}")
        subprocess.run([sys.executable, str(SCRIPT)], check=True)
    subprocess.run([str(BINARY), "--version"], check=True, stdout=subprocess.DEVNULL)


def desktop(plan, home, data):
    # The settings transaction tracks this override for uninstall and rollback.
    if not (home / ".local/bin/zdwm-xournal").is_file():
        return
    name = "com.github.xournalpp.xournalpp.desktop"
    source = Path("/usr/share/applications") / name
    target = data / "applications" / name
    launcher = home / ".local/bin/zdwm-xournal"
    if not source.is_file():
        print("Xournal++: native desktop entry unavailable.")
        return
    command = str(launcher).replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`").replace("%", "%%")
    text = re.sub(r"^Exec=.*$", lambda m: 'Exec="' + command + '" %F', source.read_text(), flags=re.M)
    text = re.sub(r"^DBusActivatable=.*$", "DBusActivatable=false", text, flags=re.M)
    if not target.is_symlink() and not target.exists():
        plan.add("Xournal++", target, lambda _: text)
