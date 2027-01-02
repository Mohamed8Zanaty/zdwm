import os
import shutil
import subprocess as sp
import sys
from pathlib import Path

from . import VERSION
from .model import (
    GEN,
    HOME,
    PROFILES,
    ROOT,
    THEMES,
    command,
    imported,
    load,
    require,
)

LAUNCH_ITEMS = ("terminal", "editor", "files", "browser", "player", "menu", "run", "capture")


def launch(item, c):
    if c["gtk_theme"] and os.getenv("GTK_THEME") in ("zdwm", "EmeraldMidnight", "EmeraldFirefox"):
        os.environ.pop("GTK_THEME", None)
    os.environ["TERMINAL"] = command(c["terminal"])[0]
    if item in ("menu", "run"):
        if shutil.which("rofi"):
            args = [
                "rofi",
                "-show",
                "drun" if item == "menu" else "run",
                "-show-icons",
                "-icon-theme",
                c["icons"],
                "-terminal",
                command(c["terminal"])[0],
                "-theme",
                GEN / "launcher.rasi",
            ]
        else:
            from .render import palette

            p = palette(c)
            args = [
                "dmenu_run",
                "-nb",
                p["surface"],
                "-nf",
                p["text"],
                "-sb",
                p["primary"],
                "-sf",
                p["on_accent"],
            ]
    elif item == "capture":
        folder = HOME / "Pictures/Screenshots"
        folder.mkdir(parents=True, exist_ok=True)
        args = ["flameshot", "full", "-p", folder]
    else:
        args = command(c[item])
        if args == ["kitty"]:
            if (c["prompt"], c["history"]) != ("Existing", "Existing"):
                args += ["bash", "--rcfile", GEN / "bashrc"]
        if args == ["dolphin"] and c["qt_theme"]:
            args += ["-stylesheet", GEN / "dolphin.qss"]
    os.execvp(args[0], args)


def main():
    # The installed bindings use these exact forms. Leave help, invalid arguments
    # and other invocations to argparse.
    argv = sys.argv[1:]
    if os.geteuid() != 0:
        if len(argv) == 2 and argv[0] == "launch" and argv[1] in LAUNCH_ITEMS:
            return launch(argv[1], load())
        if argv == ["picker", "serve"]:
            from .portal import Backend

            return Backend().run()
        if argv in (["session"], ["session", "--preview"]):
            from .session import session

            return session("--preview" in argv)

    import argparse

    parser = argparse.ArgumentParser(prog="zdwm", description="Manage your zdwm desktop")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("version", "backup", "update", "logout"):
        sub.add_parser(cmd)
    sub.add_parser("login", help="Select the desktop for the legacy v1 session entry").add_argument(
        "choice", choices=["zdwm", "legacy"]
    )
    picker = sub.add_parser("picker", help="Manage or test the FileChooser portal")
    picker.add_argument(
        "action",
        choices=[
            "enable",
            "restore",
            "single",
            "multiple",
            "folder",
            "folders",
            "save",
            "serve",
            "check",
            "gtk3",
            "gtk4",
            "qt",
        ],
    )
    picker.add_argument("extra", nargs=argparse.REMAINDER)
    sub.add_parser("settings").add_argument("page", nargs="?", default="Overview")
    sub.add_parser("session").add_argument("--preview", action="store_true")
    sub.add_parser("shortcuts").add_argument("--list", action="store_true")
    sub.add_parser("restore").add_argument("snapshot", nargs="?")
    doc = sub.add_parser("doctor")
    doc.add_argument("--theme", action="store_true")
    doc.add_argument("--fix", action="store_true")
    doc.add_argument("--yes", action="store_true")
    for cmd, actions in (
        ("theme", ["list", "current", "apply", "previous"]),
        ("profile", ["list", "apply", "save", "import", "export"]),
    ):
        p = sub.add_parser(cmd)
        p.add_argument("action", choices=actions)
        p.add_argument("name", nargs="?")
    sub.add_parser("wallpaper").add_argument("path", type=Path)
    sub.add_parser("custom").add_argument("index", type=int)
    sub.add_parser("launch").add_argument("item", choices=LAUNCH_ITEMS)
    args = parser.parse_args()
    require(os.geteuid() != 0, "Run as your desktop user")
    cmd = args.cmd
    if cmd == "picker":
        if args.action in ("enable", "restore"):
            from . import store

            rev = store.revision()
            store.apply(dict(load(), picker_enabled=args.action == "enable"), rev)
            print("Saved. Restart Firefox and log in again for portal discovery.")
            return
        if args.action in ("gtk3", "gtk4", "qt"):
            argv = args.extra
            require(argv, "Specify an application to launch")
            if load()["picker_enabled"]:
                key, value = {
                    "gtk3": ("GTK_USE_PORTAL", "1"),
                    "gtk4": ("GDK_DEBUG", "portals"),
                    "qt": ("QT_QPA_PLATFORMTHEME", "xdgdesktopportal"),
                }[args.action]
                os.environ[key] = value
            os.execvp(argv[0], argv)
        if args.action == "check":
            from .picker import check_filter

            return check_filter()
        from .portal import Backend, test_dialog

        if args.action == "serve":
            return Backend().run()
        code, results = test_dialog(args.action, int(args.extra[0]) if args.extra else 0)
        print(
            f"Selected {len(results.get('uris', []))} item(s)"
            if code == 0
            else "Cancelled"
            if code == 1
            else "Picker failed"
        )
        return int(code > 1)
    if cmd == "launch":
        return launch(args.item, load())
    if cmd == "version":
        print("zdwm " + VERSION)
        return
    if cmd == "session":
        from .session import session

        return session(args.preview)

    from . import store

    if cmd == "login":
        from .model import STATE

        target = STATE / "login"
        with store.lock():
            if target.exists():
                require(target.read_text().strip() in ("legacy", "zdwm"), "Unknown login selection")
                store.write(STATE / "login.previous", target.read_text())
            store.write(target, args.choice + "\n")
        print("Next launch through the v1 entry:", args.choice)
        return
    if cmd == "backup":
        print(store.backup())
        return
    if cmd == "logout":
        require(os.getenv("ZDWM_SOCKET"), "No zdwm session")
        os.execv(ROOT / "scripts/power.sh", ["power.sh", "logout"])
    if cmd == "update":
        from .model import STATE

        file = STATE / "source"
        root = Path(file.read_text()) if file.is_file() else ROOT
        require((root / ".git").exists(), "Run ./install.sh again from the updated source checkout")
        require(
            not sp.check_output(["git", "-C", root, "status", "--porcelain"]).strip(),
            "Preserve local edits before updating",
        )
        require(sp.call(["git", "-C", root, "pull", "--ff-only"]) == 0, "Fast-forward unavailable")
        os.execv(root / "install.sh", [str(root / "install.sh"), "--upgrade"])
    if cmd == "doctor":
        from .system import doctor, theme_report

        if args.fix:
            print("Regenerate zdwm files from validated preferences and keep a backup.")
            if args.yes or input("Continue? [y/N] ").lower() == "y":
                store.apply(load(), store.revision())
        if args.theme:
            issues, notes = theme_report()
            print("\n".join(notes))
            return int(bool(issues))
        issues, notes = doctor()
        print("\n".join([*(issues or ["Core checks passed"]), *notes]))
        return int(bool(issues))
    rev = store.revision()
    if cmd == "restore":
        history = store.history()
        require(history, "No backups yet")
        path = next(
            (p for p in history if not args.snapshot or args.snapshot in (p.name, p.stem, str(p))),
            None,
        )
        require(path, "Unknown snapshot")
        store.apply(load(path), rev, repair=True)
        print("Restored", path.name)
        return
    c = load()
    if cmd in ("settings", "shortcuts"):
        if getattr(args, "list", False) or cmd == "shortcuts" and not have_widgets():
            tool = ROOT / "scripts/emerald-keys.py"
            os.execv(tool, [str(tool), *(["--list"] if args.list else [])])
        require(have_widgets(), "Install python3-pyside6-widgets with XBPS")
        from .gui import show

        return show("Keyboard" if cmd == "shortcuts" else args.page)
    if cmd == "custom":
        require(0 <= args.index < len(c["custom"]), "Unknown custom binding")
        argv = command(c["custom"][args.index]["command"])
        os.execvp(argv[0], argv)
    if cmd == "theme":
        if args.action == "list":
            print(*THEMES, sep="\n")
            return
        if args.action == "current":
            print(c["theme"])
            return
        if args.action == "previous":
            for path in store.history():
                try:
                    previous = load(path)
                except ValueError:
                    continue
                if previous["theme"] != c["theme"]:
                    for key in ("theme", "wallpaper", "accent", "mode"):
                        c[key] = previous[key]
                    break
            else:
                raise ValueError("No earlier theme")
        else:
            require(args.name in THEMES, "Choose a theme from zdwm theme list")
            c.update(theme=args.name, wallpaper="", accent="", mode="Automatic")
    if cmd == "wallpaper":
        path = args.path.resolve()
        if path.parent == ROOT / "wallpapers" and path.stem in THEMES:
            from .model import CONFIG

            saved = CONFIG / "wallpapers" / (store.digest(path.read_bytes()) + ".svg")
            if not saved.exists():
                store.write(saved, path.read_bytes())
            path = saved
        c["wallpaper"] = str(path)
    if cmd == "profile":
        if args.action == "list":
            print(*(p.stem for p in PROFILES.glob("*.toml")), sep="\n")
            return
        require(args.name, "Specify a name or file")
        if args.action == "save":
            return store.save_profile(args.name, c)
        if args.action == "export":
            path = Path(args.name)
            require(not path.exists(), "Choose a new export file")
            return store.write(path, store.tomli_w.dumps(store.portable(c)))
        c = imported(Path(args.name) if args.action == "import" else store.profile(args.name), c)
    store.apply(c, rev)
    if cmd == "theme":
        from .system import theme_report

        issues, notes = theme_report()
        print("\n".join(notes))
        return int(bool(issues))
    print("Applied" if os.getenv("ZDWM_SOCKET") else "Saved for next zdwm login")


def have_widgets():
    try:
        from PySide6 import QtWidgets
    except ImportError:
        return False
    return bool(QtWidgets)
