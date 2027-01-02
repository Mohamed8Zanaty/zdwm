import os
import subprocess
import sys
from pathlib import Path

PREFIX = Path.home() / ".local/opt/xournalpp-solid"
BINARY = PREFIX / "bin/xournalpp"
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/xournal-solid.py"

def install():
    try:
        if BINARY.is_file() and os.access(BINARY, os.X_OK):
            subprocess.run([str(BINARY), "--version"], check=True)
            print("Xournal++: existing private build retained.")
            return
        if os.path.lexists(PREFIX):
            print("Xournal++: existing directory retained.")
            return
        subprocess.run([sys.executable, str(SCRIPT)], check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Xournal++: private build unavailable: {exc}")


def install_desktop():
    import re
    import tempfile
    import shutil

    name = "com.github.xournalpp.xournalpp.desktop"
    source = Path("/usr/share/applications") / name
    target = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications" / name
    launcher = Path.home() / ".local/bin/zdwm-xournal"
    if not source.is_file():
        print("Xournal++: native desktop entry unavailable.")
        return
    command = str(launcher).replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`").replace("%", "%%")
    text = re.sub(r"^Exec=.*$", lambda m: 'Exec="' + command + '" %F', source.read_text(), flags=re.M)
    text = re.sub(r"^DBusActivatable=.*$", "DBusActivatable=false", text, flags=re.M)
    if target.is_symlink():
        print("Xournal++: existing desktop symlink retained.")
        return
    if target.exists() and target.read_text() != text:
        print("Xournal++: existing custom desktop entry retained.")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=target.parent, delete=False) as f:
        f.write(text)
        temporary = Path(f.name)
    temporary.chmod(0o644)
    temporary.replace(target)
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(target.parent)], check=False)
    print("Xournal++: application launcher configured.")


_build_private = install

def install():
    _build_private()
    install_desktop()
