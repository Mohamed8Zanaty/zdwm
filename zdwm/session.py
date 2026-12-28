"""X11 session owner. Only processes started here are signalled on reload/exit."""

import contextlib
import os
import select
import shutil
import socket
import subprocess as sp
import tempfile
import time

from .model import GEN, HOME, PAGES, ROOT, STATE, command, load, require
from .render import wall
from .store import apply, lock, revision


def run(*args, timeout=8):
    r = sp.run(args, text=True, capture_output=True, timeout=timeout)
    require(not r.returncode, r.stderr.strip()[:400] or str(args[0]) + " failed")
    return r.stdout


def running(name):
    return (
        shutil.which("pgrep")
        and sp.call(["pgrep", "-u", str(os.getuid()), "-x", name], stdout=sp.DEVNULL)
        == 0
    )


def keyboard(c):
    args = ["setxkbmap", "-layout", c["keyboard"], "-option", ""]
    if "," in c["keyboard"]:
        args.extend(["-option", "grp:" + c["switch"]])
    if c["caps"] != "Normal":
        args.extend(
            [
                "-option",
                {
                    "Escape": "caps:escape",
                    "Control": "ctrl:nocaps",
                    "Disabled": "caps:none",
                }[c["caps"]],
            ]
        )
    run(*args)
    run("xset", "r", "rate", str(c["delay"]), str(c["repeat"]))
    if c["numlock"] != "Unchanged":
        run("numlockx", c["numlock"].lower())


def environment(c):
    os.environ.update(
        XDG_CURRENT_DESKTOP="dwm",
        XDG_SESSION_DESKTOP="zdwm",
        XDG_SESSION_TYPE="x11",
        ZDWM_GEN=str(GEN),
        ZDWM_WM_CONFIG=str(GEN / "wm"),
        FONTCONFIG_FILE=str(GEN / "fonts.conf"),
        XCURSOR_THEME=c["cursor"],
        XCURSOR_SIZE=str(c["cursor_size"]),
        ZDWM_LID=c["lid"],
        ZDWM_IDLE=str(c["lock_minutes"] * 60),
    )
    for key, default, head in [
        (
            "PATH",
            "/usr/local/bin:/usr/bin",
            [ROOT / "bin", ROOT / "scripts", HOME / ".local/bin"],
        ),
        ("XDG_DATA_DIRS", "/usr/local/share:/usr/share", [GEN / "share"]),
        ("XDG_CONFIG_DIRS", "/etc/xdg", [GEN / "xdg"]),
    ]:
        os.environ[key] = ":".join(
            dict.fromkeys(
                [*map(str, head), *filter(None, os.getenv(key, default).split(":"))]
            )
        )
    if c["gtk_theme"]:
        os.environ["GTK_THEME"] = "zdwm"
    if c["qt_theme"]:
        os.environ.update(QT_QPA_PLATFORMTHEME="qt5ct", QT_STYLE_OVERRIDE="Fusion")
    os.environ["TERMINAL"] = command(c["terminal"])[0]
    os.environ["BROWSER"] = command(c["browser"])[0]
    os.environ["EDITOR"] = command(c["editor"])[0]


def stop(child):
    if child and child.poll() is None:
        child.terminate()
        try:
            child.wait(3)
        except sp.TimeoutExpired:
            child.kill()
            child.wait()


class Session:
    def __init__(self, c, preview):
        self.c = c
        self.preview = preview
        self.children = {}
        self.delayed = []
        self.launched = []
        self.log = None

    def start(self, name, *args, optional=False, owned=True):
        if optional and not shutil.which(str(args[0])):
            print("Unavailable", args[0], file=self.log, flush=True)
            return
        child = sp.Popen(args, stdout=self.log, stderr=self.log, start_new_session=True)
        if owned:
            self.children[name] = child
        else:
            self.launched.append(child)
        return child

    def compositor(self, c):
        stop(self.children.pop("picom", None))
        if c["picom"] and not self.preview:
            p = self.start(
                "picom", "picom", "--config", GEN / "picom.conf", optional=True
            )
            if p:
                time.sleep(0.25)
                require(p.poll() is None, "Picom did not start. See the session log.")

    def desktop(self, c, previous=None):
        def changed(*keys):
            return previous is None or any(previous[k] != c[k] for k in keys)

        def section(page):
            return [k for fields in PAGES[page].values() for k in fields]

        if changed("theme", "wallpaper", "scaling"):
            run("feh", "--no-fehbg", "--bg-" + c["scaling"], wall(c))
        if changed(*section("Keyboard")):
            keyboard(c)
        if self.preview:
            return
        if changed("lock_minutes"):
            run("xset", "s", str(c["lock_minutes"] * 60), "0")
        if changed("display_sleep") and "Standby:" in run("xset", "q"):
            run("xset", "dpms", "0", "0", str(c["display_sleep"] * 60))
        if changed(
            "gtk_theme",
            "font",
            "font_size",
            "icons",
            "cursor",
            "cursor_size",
            "dpi",
            "reduced_motion",
            "theme",
            "accent",
            "mode",
        ):
            if "settings" in self.children:
                stop(self.children.pop("settings"))
            self.start(
                "settings", "xsettingsd", "-c", GEN / "xsettingsd.conf", optional=True
            )
        if (
            c["dunst"]
            and "dunst" in self.children
            and self.children["dunst"].poll() is None
        ):
            if previous is not None and changed(
                "theme",
                "mode",
                "accent",
                "bar_height",
                "font_size",
                *section("Notifications"),
            ):
                run("dunstctl", "reload", GEN / "dunstrc")
            if changed("quiet"):
                if previous is None:
                    time.sleep(0.2)
                run("dunstctl", "set-paused", str(c["quiet"]).lower())
        if changed("picom", "theme", "mode", *PAGES["Appearance"]["Effects"]):
            self.compositor(c)

    def reload(self, rev):
        require(revision() == rev, "Settings changed")
        c = load()
        before = self.c
        # On failure compare the compensating reload against the attempted values.
        self.c = c
        self.desktop(c, before)
        run("xprop", "-root", "-f", "_ZDWM_RELOAD", "8s", "-set", "_ZDWM_RELOAD", rev)
        for _ in range(20):
            if rev in run("xprop", "-root", "_ZDWM_REVISION"):
                self.c = c
                return
            time.sleep(0.05)
        raise RuntimeError("No window manager acknowledgement")

    def startup(self):
        c = self.c
        if self.preview:
            return
        if c["pipewire"] and not running("pipewire"):
            self.start("audio", "pipewire", optional=True)
        if c["copyq"] and not running("copyq"):
            self.start("copyq", "copyq", optional=True)
        if c["dunst"] and not running("dunst"):
            self.start("dunst", "dunst", "-config", GEN / "dunstrc", optional=True)
        if c["tracker"] and shutil.which("ct"):
            tracker = STATE.parent / "coursetrack"
            tracker.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.start(
                "tracker",
                "flock",
                "-n",
                "-F",
                tracker / "tracker.lock",
                "ct",
                "track",
                optional=True,
            )
        if c["touchpad"] and shutil.which("xinput"):
            for name in run("xinput", "list", "--name-only").splitlines():
                if "Touchpad" not in name:
                    continue
                for prop, value in (
                    ("Tapping Enabled", "1"),
                    ("Tapping Drag Enabled", "1"),
                    ("Disable While Typing Enabled", "1"),
                    ("Accel Speed", "0.25"),
                    ("Natural Scrolling Enabled", "1"),
                ):
                    sp.run(
                        ["xinput", "set-prop", name, "libinput " + prop, value],
                        stderr=self.log,
                    )
        self.start("lock", ROOT / "scripts/lid-lock.sh")
        self.start("bar", "emerald-bar.py", "--status")
        self.delayed = sorted(
            (time.monotonic() + r["delay"], command(r["command"]))
            for r in c["startup"]
            if r["enabled"]
        )

    def serve(self, sock):
        try:
            wm = self.start("wm", ROOT / "dwm/dwm")
            for _ in range(40):
                if revision() in run("xprop", "-root", "_ZDWM_REVISION"):
                    break
                time.sleep(0.05)
            require(
                wm.poll() is None, "Window manager failed to start. See session.log"
            )
            self.startup()
            try:
                self.desktop(self.c)
            except (ValueError, OSError, sp.SubprocessError) as e:
                print(e, file=self.log, flush=True)
            while wm.poll() is None:
                # Reap finished applications without taking ownership of their lifetime.
                self.launched = [p for p in self.launched if p.poll() is None]
                for name, child in tuple(self.children.items()):
                    if name != "wm" and child.poll() is not None:
                        print(
                            name, "exited", child.returncode, file=self.log, flush=True
                        )
                        del self.children[name]
                while self.delayed and self.delayed[0][0] <= time.monotonic():
                    _, args = self.delayed.pop(0)
                    try:
                        self.start("", *args, owned=False)
                    except OSError as e:
                        print(e, file=self.log, flush=True)
                if not select.select([sock], [], [], 1)[0]:
                    continue
                conn, _ = sock.accept()
                with conn:
                    conn.settimeout(2)
                    try:
                        msg = conn.recv(256).decode()
                        if msg == "logout":
                            conn.sendall(b"ok")
                            return 0
                        require(msg.startswith("reload "), "Unknown request")
                        self.reload(msg[7:])
                        conn.sendall(b"ok")
                    except Exception as e:
                        with contextlib.suppress(OSError):
                            conn.sendall(str(e).encode()[:4000])
            return wm.returncode
        finally:
            for child in reversed(self.children.values()):
                stop(child)


def session(preview=False):
    require(os.getenv("DISPLAY"), "Start from an X11 session or startx")
    require(not os.getenv("ZDWM_SOCKET"), "Already in a zdwm session")
    if not os.getenv("DBUS_SESSION_BUS_ADDRESS"):
        os.execvp(
            "dbus-run-session",
            [
                "dbus-run-session",
                "--",
                str(ROOT / "bin/zdwm"),
                "session",
                *(["--preview"] if preview else []),
            ],
        )
    require(
        "window id #" not in run("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"),
        "A window manager is already running on this display",
    )
    with lock("active", shared=True):
        return start_session(preview)


def start_session(preview):
    rev = revision()
    c = load()
    apply(c, rev, live=False)
    environment(c)
    os.chdir(HOME)
    with (
        tempfile.TemporaryDirectory(
            dir=os.getenv("XDG_RUNTIME_DIR"), prefix="zdwm-"
        ) as folder,
        socket.socket(socket.AF_UNIX) as sock,
        (STATE / "session.log").open("a") as log,
    ):
        os.environ.setdefault("XDG_RUNTIME_DIR", folder)
        os.environ["ZDWM_SOCKET"] = folder + "/control"
        sock.bind(os.environ["ZDWM_SOCKET"])
        sock.listen()
        s = Session(c, preview)
        s.log = log
        return s.serve(sock)
