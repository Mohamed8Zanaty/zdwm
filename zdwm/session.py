"""X11 session owner. Only processes started here are signalled on reload/exit."""

import contextlib
import os
import select
import shutil
import signal
import socket
import subprocess as sp
import tempfile
import time

from .audio import run as audio_probe
from .model import DATA, GEN, HOME, PAGES, ROOT, STATE, command, load, require
from .render import palette, rgb, wall
from .store import apply, lock, revision, write


def run(*args, timeout=8):
    r = sp.run(args, text=True, capture_output=True, timeout=timeout)
    require(not r.returncode, r.stderr.strip()[:400] or str(args[0]) + " failed")
    return r.stdout


def running(name):
    return (
        shutil.which("pgrep")
        and sp.call(["pgrep", "-u", str(os.getuid()), "-x", name], stdout=sp.DEVNULL) == 0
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
    # Use stable launch paths across upgrades. The supervisor itself stays pinned.
    base = DATA / "current" if (DATA / "current").resolve() == ROOT else ROOT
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
            [base / "bin", base / "scripts", HOME / ".local/bin"],
        ),
        ("XDG_DATA_DIRS", "/usr/local/share:/usr/share", [GEN / "share"]),
        ("XDG_CONFIG_DIRS", "/etc/xdg", [GEN / "xdg"]),
    ]:
        os.environ[key] = ":".join(
            dict.fromkeys([*map(str, head), *filter(None, os.getenv(key, default).split(":"))])
        )
    # GTK_THEME pins the name and prevents XSettings theme changes.
    if c["gtk_theme"] or os.getenv("GTK_THEME") in ("EmeraldMidnight", "EmeraldFirefox", "zdwm"):
        os.environ.pop("GTK_THEME", None)
    if c["gtk_theme"]:
        os.environ["GTK2_RC_FILES"] = os.pathsep.join(
            [
                os.getenv("GTK2_RC_FILES", "/etc/gtk-2.0/gtkrc:" + str(HOME / ".gtkrc-2.0")),
                str(GEN / "gtkrc"),
            ]
        )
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


@contextlib.contextmanager
def child_events():
    # A byte stays readable even if a child exits between poll() and select().
    reader, writer = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
    previous = signal.signal(signal.SIGCHLD, lambda *_: None)
    wakeup = signal.set_wakeup_fd(writer, warn_on_full_buffer=False)
    try:
        yield reader
    finally:
        signal.set_wakeup_fd(wakeup)
        signal.signal(signal.SIGCHLD, previous)
        os.close(reader)
        os.close(writer)


class Session:
    def __init__(self, c, preview):
        self.c = c
        self.preview = preview
        self.children = {}
        self.delayed = []
        self.launched = []
        self.log = None
        self.audio_check = None
        self.prior_scheme = None
        self.native_bar = False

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
            p = self.start("picom", "picom", "--config", GEN / "picom.conf", optional=True)
            if p:
                time.sleep(0.25)
                require(p.poll() is None, "Picom did not start. See the session log.")

    def color_scheme(self, c):
        """Publish the OS light/dark preference for Firefox and Libadwaita."""
        if not shutil.which("gsettings"):
            return
        key = ("org.gnome.desktop.interface", "color-scheme")
        if self.prior_scheme is None:
            if (
                not c["gtk_theme"]
                or sp.run(
                    ["gsettings", "writable", *key], capture_output=True, timeout=3
                ).stdout.strip()
                != b"true"
            ):
                return
            self.prior_scheme = run("gsettings", "get", *key).strip()
            write(STATE / "previous-color-scheme", self.prior_scheme)
        light = sum(rgb(palette(c)["background"])) > 400
        wanted = "prefer-light" if light else "prefer-dark"
        if not c["gtk_theme"]:
            wanted = self.prior_scheme
        if run("gsettings", "get", *key).strip().strip("'") != wanted.strip("'"):
            run("gsettings", "set", *key, wanted)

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
            self.color_scheme(c)
            settings = self.children.get("settings")
            if settings and settings.poll() is None:
                settings.send_signal(signal.SIGHUP)
            else:
                settings = self.start(
                    "settings", "xsettingsd", "-c", GEN / "xsettingsd.conf", optional=True
                )
            if settings:
                time.sleep(0.08)
                require(settings.poll() is None, "xsettingsd failed. See session.log")
        if c["dunst"] and "dunst" in self.children and self.children["dunst"].poll() is None:
            if previous is not None and changed(
                "theme",
                "mode",
                "accent",
                "bar_height",
                "font_size",
                "icons",
                "dpi",
                "arabic_font",
                *PAGES["Appearance"]["Typography"],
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

    def audio(self):
        # A detached "pipewire -c pipewire-pulse.conf" has the same comm
        # as the core server. Probe the socket before starting anything.
        if not (audio_probe("wpctl", "status") or audio_probe("pw-cli", "info", "0")):
            if audio_probe("pactl", "info"):
                return
            self.start("audio", "pipewire", optional=True)
        # Void normally starts both through context.exec. Give that a chance
        # before filling in missing services on installations without drop-ins.
        self.audio_check = time.monotonic() + 3

    def audio_helpers(self):
        if not self.audio_check or time.monotonic() < self.audio_check:
            return
        self.audio_check = None
        status = audio_probe("wpctl", "status")
        if not status:
            return
        if "WirePlumber" not in status and not running("wireplumber"):
            self.start("policy", "wireplumber", optional=True)
        if shutil.which("pactl") and not audio_probe("pactl", "info"):
            self.start("pulse", "pipewire-pulse", optional=True)

    def start_bar(self, native=True):
        binary = ROOT / "bin/zdwmd"
        if native and os.access(binary, os.X_OK):
            try:
                self.start("bar", binary)
                self.native_bar = True
                return
            except OSError as exc:
                print(exc, file=self.log, flush=True)
        self.native_bar = False
        self.start("bar", ROOT / "scripts/emerald-bar.py", "--status")

    def startup(self):
        c = self.c
        if self.preview:
            return
        if c["pipewire"]:
            self.audio()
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
        self.start_bar()
        self.delayed = sorted(
            (time.monotonic() + r["delay"], command(r["command"]))
            for r in c["startup"]
            if r["enabled"]
        )

    def serve(self, sock):
        with child_events() as changes:
            return self.supervise(sock, changes)

    def supervise(self, sock, changes):
        try:
            wm = self.start("wm", ROOT / "dwm/dwm")
            for _ in range(40):
                if revision() in run("xprop", "-root", "_ZDWM_REVISION"):
                    break
                time.sleep(0.05)
            require(wm.poll() is None, "Window manager failed to start. See session.log")
            self.startup()
            try:
                self.desktop(self.c)
            except (ValueError, OSError, sp.SubprocessError) as e:
                print(e, file=self.log, flush=True)
            while wm.poll() is None:
                self.audio_helpers()
                # Reap finished applications without taking ownership of their lifetime.
                self.launched = [p for p in self.launched if p.poll() is None]
                for name, child in tuple(self.children.items()):
                    if name != "wm" and child.poll() is not None:
                        print(name, "exited", child.returncode, file=self.log, flush=True)
                        del self.children[name]
                        if name == "bar" and self.native_bar and child.returncode != 0:
                            self.start_bar(native=False)
                while self.delayed and self.delayed[0][0] <= time.monotonic():
                    _, args = self.delayed.pop(0)
                    try:
                        self.start("", *args, owned=False)
                    except OSError as e:
                        print(e, file=self.log, flush=True)
                deadline = self.audio_check
                if self.delayed:
                    deadline = min(deadline, self.delayed[0][0]) if deadline else self.delayed[0][0]
                timeout = max(0, deadline - time.monotonic()) if deadline else None
                ready = select.select([sock, changes], [], [], timeout)[0]
                if changes in ready:
                    os.read(changes, 65536)
                if sock not in ready:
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
            if self.prior_scheme is not None:
                with contextlib.suppress(OSError, ValueError, sp.SubprocessError):
                    self.color_scheme(dict(self.c, gtk_theme=False))
            for name, child in reversed(self.children.items()):
                if name == "audio" and child.poll() is None:
                    # Include only the helpers spawned in our own new process group.
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGTERM)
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
    if not preview:
        # Import only the display and desktop lookup paths into the existing bus.
        # D-Bus owns activation and uniqueness of the frontend and backends.
        keys = (
            "DISPLAY",
            "XAUTHORITY",
            "XDG_CURRENT_DESKTOP",
            "XDG_SESSION_TYPE",
            "XDG_DATA_DIRS",
            "XDG_CONFIG_DIRS",
            "XDG_CONFIG_HOME",
            "XDG_DATA_HOME",
            "XDG_STATE_HOME",
            "XDG_RUNTIME_DIR",
            "PATH",
            "FONTCONFIG_FILE",
        )
        run("dbus-update-activation-environment", *(k for k in keys if os.environ.get(k)))
    os.chdir(HOME)
    with (
        tempfile.TemporaryDirectory(dir=os.getenv("XDG_RUNTIME_DIR"), prefix="zdwm-") as folder,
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
