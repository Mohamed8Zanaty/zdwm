"""Real dwm, hotkeys and PySide integration on an isolated Xvfb only."""

# ruff: noqa: E402 -- import the selected installation after setting sys.path
import os
import shutil
import subprocess as sp
import sys
import tempfile
import time
import zipfile
from pathlib import Path

assert os.environ["XDG_CURRENT_DESKTOP"] == "test" and os.environ["HOME"].endswith("/demo home")
root = Path.home() / ".local/share/zdwm/current"
sys.path.insert(0, str(root.resolve()))
import runpy

from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QPushButton

from zdwm import integrations, render, store
from zdwm.gui import PATHS, Center
from zdwm.model import GEN, THEMES, load

size = sys.argv[1]
capture = os.getenv("ZDWM_CAPTURE")
session = None
status = None
failures = []
app = QApplication(["zdwm-control-center"])
app.setStyle("Fusion")
app.setFont(QFont("Noto Sans", 10))
screen = app.primaryScreen()
assert size == f"{screen.size().width()}x{screen.size().height()}"


def wait(t=0.2):
    deadline = time.monotonic() + t
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)


def call(*args):
    return sp.check_output(args, timeout=30, text=True, stderr=sp.STDOUT).strip()


def switch():
    # xdotool restores the keyboard group. Inject actual modifier press/release events.
    import ctypes as ct

    x = ct.CDLL("libX11.so.6")
    test = ct.CDLL("libXtst.so.6")
    x.XOpenDisplay.restype = ct.c_void_p
    d = ct.c_void_p(x.XOpenDisplay(None))
    assert d
    for code in (64, 50, -50, -64):
        test.XTestFakeKeyEvent(d, abs(code), int(code > 0), 0)
    x.XSync(d, 0)
    x.XCloseDisplay(d)
    wait(0.1)


def key(s):
    call("xdotool", "key", "--clearmodifiers", s)
    wait(0.15)


def until(fn):
    for _ in range(100):
        if fn():
            return
        wait(0.06)
    raise RuntimeError("Timeout waiting for " + str(fn))


def shot(name):
    wait(0.3)
    if capture:
        path = Path(capture) / (size + "-" + name + ".png")
        assert screen.grabWindow(0).save(str(path))


def active(x):
    image = screen.grabWindow(0).toImage()
    return image.pixelColor(x, 6).name()


def terminal_themes():
    """Check a real, already-running terminal and Picom pixels after every change."""
    cfg = load()
    cfg.update(smart_gaps=False, fade=False, opacity=100)
    store.apply(cfg)
    term = sp.Popen(["kitty", "sleep", "180"])
    try:
        until(lambda: list(integrations.kitty_processes()))
        for name in [*THEMES, THEMES[0]]:
            call("zdwm", "theme", "apply", name)
            wait(0.35)
            assert (GEN / "kitty.conf").is_file()
            assert term.poll() is None
            p = render.PALETTES[name]
            assert active(20) == p["selection"].lower()
            # Start after the client has painted. Xvfb has no vblank or GPU
            # texture updates, so take one composited frame per palette.
            comp = sp.Popen(["picom", "--no-vsync", "--config", GEN / "picom.conf"])
            try:
                wait(0.55)
                assert comp.poll() is None
                shot("terminal-" + name)
                frame = screen.grabWindow(0).toImage()

                def check(x, y, expected, frame=frame):
                    color = frame.pixelColor(x, y).getRgb()[:3]
                    assert max(abs(i - j) for i, j in zip(color, render.rgb(expected))) < 22, (
                        x,
                        y,
                        color,
                        expected,
                    )

                check(130, 100, p["background"])
                for x in (14, frame.width() - 15):
                    for y in (46, frame.height() - 15):
                        check(x, y, p["focus"])
            finally:
                comp.terminate()
                comp.wait(timeout=5)
            key("super+ctrl+f")
            frame = screen.grabWindow(0).toImage()
            assert frame.pixelColor(0, 0).name() == p["background"].lower()
            key("super+ctrl+f")
            key("super+2")
            key("super+1")
    finally:
        term.terminate()
        term.wait(timeout=5)


def archive_tabs(clients):
    """Exercise the real fzf queue and Yazi key events inside the test display."""
    with tempfile.TemporaryDirectory(dir=Path.home()) as tmp:
        folder = Path(tmp)
        dest = folder / "new folder"
        dest.mkdir()
        source = folder / "University.zip"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("NN/محاضرة 02.pdf", b"selected")
            archive.writestr("Resources/skip.mp4", b"skip" * 100_000)
        p = sp.Popen(["zdwm-files", source.as_uri()])
        until(lambda: "0x" in clients())
        wait(1.4)
        key("Return")
        wait(1)
        key("Return")
        wait(0.4)
        key("ctrl+y")
        wait(0.6)
        key("ctrl+t")
        key("Return")
        key("ctrl+v")
        wait(0.8)
        key("Return")
        target = dest / "محاضرة 02.pdf"
        until(target.is_file)
        assert list(dest.iterdir()) == [target] and target.read_bytes() == b"selected"
        key("ctrl+shift+Tab")
        key("q")
        until(lambda: "0x" not in clients())
        assert p.wait(timeout=5) == 0


def test():
    global session, status
    start = time.monotonic()
    c = load()
    c.update(
        inner_gap=10,
        theme=THEMES[0],
        modules=["cpu", "ram", "keys", "clock", "power"],
        show_title=True,
        wallpaper="",
        interval=2,
        keyboard="us,eg",
        layout="Tile",
        bindings={},
        custom=[],
    )
    store.apply(c)
    session = sp.Popen(["zdwm", "session", "--preview"])
    until(lambda: store.revision() in call("xprop", "-root", "_ZDWM_REVISION"))
    print("WM ready", size, round(time.monotonic() - start, 3), "s", flush=True)
    os.environ["ZDWM_SOCKET"] = str(
        next(Path(os.environ["XDG_RUNTIME_DIR"]).glob("zdwm-*/control"))
    )
    os.environ["ZDWM_GEN"] = str(GEN)
    until(lambda: "us,eg" in call("setxkbmap", "-query"))
    assert "grp:alt_shift_toggle" in call("setxkbmap", "-query")
    bar = runpy.run_path(str(root / "scripts/emerald-bar.py"))
    assert bar["keyboard"]() == "EN"
    switch()
    assert bar["keyboard"]() == "AR", bar["keyboard"]()
    key("super+3")
    assert active(20) != active(62), (active(20), active(62))
    switch()
    assert bar["keyboard"]() == "EN"
    key("super+1")
    first = active(20)
    assert first.lower() == "#174b3b", first
    status = sp.Popen(
        [root / "scripts/emerald-bar.py", "--status"],
        env=dict(os.environ, XDG_CURRENT_DESKTOP="test"),
    )
    until(lambda: "ZB1|" in call("xprop", "-root", "WM_NAME"))
    # Verify the key starts the installed GUI, then close that test window only.
    key("super+c")

    def clients():
        return call("xprop", "-root", "_NET_CLIENT_LIST")

    until(lambda: "0x" in clients())
    window = clients().split()[-1]
    print(call("xprop", "-id", window, "WM_CLASS"))
    assert "Control Center" in call("xprop", "-id", window, "_NET_WM_NAME")
    key("super+q")
    until(lambda: "0x" not in clients())
    key("super+e")
    until(lambda: "0x" in clients())
    window = clients().split()[-1]
    assert '"zdwm-files", "zdwm-files"' in call("xprop", "-id", window, "WM_CLASS")
    wait(0.6)
    key("ctrl+w")
    assert window in clients()
    key("q")
    until(lambda: "0x" not in clients())
    key("super+Return")
    until(lambda: "0x" in clients())
    window = clients().split()[-1]
    assert "kitty" in call("xprop", "-id", window, "WM_CLASS").lower()
    wait(0.4)
    key("ctrl+d")
    until(lambda: "0x" not in clients())
    if size == "1920x1080":
        archive_tabs(clients)
    w = Center("Appearance")
    w.error = lambda e: failures.append(str(e))
    w.ask = lambda *args: True
    w.show()
    wait(0.4)
    w.setWindowTitle("zdwm Control Center")
    shot("desktop")
    for name in PATHS:
        w.navigate(name)
        wait(0.13)
        assert w.body.width() <= w.scroll.viewport().width(), name
        assert w.state.width() > 240, (name, w.state.width())
        for b in w.body.findChildren(QPushButton):
            assert b.sizeHint().width() <= b.width() + 3, (name, b.text())
        if name in ("Keyboard", "Windows", "Bar & workspaces"):
            shot(name.split()[0])
    w.navigate("File Manager")
    w.inputs["preview_width"].setValue(49)
    w.inputs["files"].setCurrentText("Dolphin")
    w.commit()
    until(lambda: not w.busy)
    assert load()["preview_width"] == 49
    if shutil.which("dolphin"):
        assert load()["files"] == "dolphin"
    w.reset()
    w.commit()
    until(lambda: not w.busy)
    assert load()["files"] == "zdwm-files"
    w.navigate("Appearance")
    w.set("inner_gap", 16)
    w.cancel()
    assert w.c["inner_gap"] == 10
    w.set("inner_gap", 14)
    w.inputs["popup_size"].setValue(13)
    w.inputs["popup_weight"].setCurrentText("Medium")
    assert w.preview["body"].font().weight() == QFont.Weight.Medium
    w.reset_typography()
    assert w.c["popup_size"] == 11 and w.c["inner_gap"] == 14
    w.inputs["popup_size"].setValue(12)
    w.commit()
    until(lambda: not w.busy)
    assert load()["inner_gap"] == 14
    w.setWindowTitle("العربية · English · إعدادات سطح المكتب")
    shot("arabic")
    key("super+shift+4")
    key("super+2")
    assert active(62) == first and active(20) != first
    call("xdotool", "mousemove", "100", "15", "click", "1")
    wait(0.2)
    assert active(62) == first
    key("super+shift+1")
    key("super+1")
    w.setWindowTitle("zdwm Control Center")
    for theme in THEMES:
        w.navigate("Appearance")
        b = next(
            b
            for b in w.body.findChildren(QPushButton)
            if b.text() == theme.replace("-", " ").title()
        )
        b.click()
        wait(0.12)
        assert w.c["theme"] == theme
        w.commit()
        until(lambda: not w.busy)
        assert load()["theme"] == theme
        assert load()["popup_size"] == 12
        assert store.revision() in call("xprop", "-root", "_ZDWM_REVISION")
        assert w.isVisible() and session.poll() is None
        shot(theme)
        w.hide()
        shot("wall-" + theme)
        with sp.Popen([root / "scripts/power.sh", "--preview"]) as menu:
            try:
                geometry = call(
                    "xdotool",
                    "search",
                    "--sync",
                    "--onlyvisible",
                    "--class",
                    "^rofi$",
                    "getwindowgeometry",
                    "--shell",
                )
                bounds = dict(line.split("=", 1) for line in geometry.splitlines())
                assert int(bounds["WIDTH"]) < screen.size().width()
                assert int(bounds["HEIGHT"]) < screen.size().height()
                shot("power-" + theme)
                key("Escape")
                assert menu.wait(timeout=4) == 0
            finally:
                if menu.poll() is None:
                    menu.terminate()
        w.show()
        wait(0.15)
    w.close()
    wait(0.25)
    assert not failures, failures
    c = load()
    c["bindings"]["Toggle bar"] = "Super+y"
    c["custom"] = [dict(command="touch marker", key="Super+u")]
    store.apply(c)
    key("super+u")
    assert (Path.home() / "marker").exists()
    (Path.home() / "marker").unlink()
    key("super+y")
    assert active(20) != "#f6d7b8"
    key("super+y")
    assert active(20) == "#f6d7b8"
    assert "launcher" not in call("rofi", "-theme", GEN / "launcher.rasi", "-dump-theme")[:10]
    # A portal or application may already have activated Dunst on the test bus.
    # Give the configuration probe its own name owner and keep dunstctl on that bus.
    with sp.Popen(
        ["dbus-daemon", "--session", "--nofork", "--print-address=1"],
        stdout=sp.PIPE, text=True,
    ) as bus:
        try:
            address = bus.stdout.readline().strip()
            assert address.startswith("unix:")
            env = dict(os.environ, DBUS_SESSION_BUS_ADDRESS=address)
            p = sp.Popen(["dunst", "-config", GEN / "dunstrc"], stderr=sp.PIPE, text=True, env=env)
            try:
                wait(0.6)
                assert p.poll() is None, p.stderr.read()
                sp.run(["dunstctl", "reload", GEN / "dunstrc"], env=env, check=True, timeout=5)
                sp.run(["dunstctl", "set-paused", "true"], env=env, check=True, timeout=5)
                assert sp.check_output(["dunstctl", "is-paused"], env=env, timeout=5).strip() == b"true"
            finally:
                p.terminate()
                log = p.communicate(timeout=4)[1]
            assert "ERROR" not in log and "will have no effect" not in log, log
        finally:
            bus.terminate()
    for args in [
        ["picom", "--no-vsync", "--config", GEN / "picom.conf"],
        ["xsettingsd", "-c", GEN / "xsettingsd.conf"],
    ]:
        p = sp.Popen(args, stderr=sp.PIPE, text=True)
        wait(0.6)
        alive = p.poll() is None
        if alive:
            p.terminate()
        log = p.communicate(timeout=4)[1]
        assert alive and "ERROR" not in log and "will have no effect" not in log, log
    log = call("kitty", "--config", GEN / "kitty.conf", "/bin/true")
    assert "ERROR" not in log, log
    terminal_themes()
    print(size, len(PATHS), "pages, XKB, workspace clicks and hot reload passed", flush=True)


try:
    test()
finally:
    QThreadPool.globalInstance().waitForDone()
    if status and status.poll() is None:
        status.terminate()
        status.wait()
    if session and session.poll() is None:
        if os.environ.get("ZDWM_SOCKET"):
            store.contact("logout")
        else:
            session.terminate()
        session.wait(timeout=5)
    log = Path.home() / ".local/state/zdwm/session.log"
    if log.exists():
        print(log.read_text()[-1800:])
