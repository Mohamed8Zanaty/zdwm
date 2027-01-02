"""Black-box X11 tests on the private display and bus created by x11.sh."""

import json
import os
import signal
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

assert os.environ["XDG_CURRENT_DESKTOP"] == "dwm"
assert os.environ["HOME"].endswith("/demo home") and os.environ.get("XAUTHORITY") == str(
    Path.home().parent / "auth"
)
runtime = Path(os.environ["XDG_RUNTIME_DIR"])
root = Path.home() / ".local/share/zdwm/current"
sys.path.insert(0, str(root.resolve()))

from zdwm import model, store  # noqa: E402
from zdwm.portal import DESKTOP, OBJECT, PUBLIC, Gio, V  # noqa: E402

# Keep the caller alive to receive the public portal's asynchronous response.
CLIENT = """
import json, os, sys
from zdwm.portal import test_dialog, V
kind, parent, folder, name = sys.argv[1:]
opts = {"current_folder": V("ay", os.fsencode(folder)+b"\\0")}
if kind == "save":
    opts["current_name"] = V("s", name)
if kind == "filter":
    opts["filters"] = V("a(sa(us))", [("Text", [(0,"*.txt")])])
print(json.dumps(test_dialog(kind, int(parent), opts)))
"""


def call(*args):
    return sp.check_output(args, text=True, timeout=8).strip()


def key(*keys):
    call("xdotool", "key", "--delay", "125", *keys)
    time.sleep(0.17)


def until(predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.07)
    raise TimeoutError(predicate)


def visible(cls):
    return sp.run(
        ["xdotool", "search", "--onlyvisible", "--class", "^" + cls + "$"],
        text=True,
        capture_output=True,
    ).stdout.splitlines()


def geometry(wid):
    lines = call("xdotool", "getwindowgeometry", "--shell", wid).splitlines()
    geom = {line.split("=")[0]: int(line.split("=")[1]) for line in lines}
    return [geom[k] for k in ("X", "Y", "WIDTH", "HEIGHT")]


def response(proc, code=0, paths=()):
    data, _ = proc.communicate(timeout=6)
    result, values = json.loads(data)
    assert code == result and sorted(p.as_uri() for p in paths) == sorted(values.get("uris", [])), (
        data
    )
    return values


def exercise(folder):
    width, height = map(int, call("xdotool", "getdisplaygeometry").split())
    key("super+4")
    with sp.Popen(["kitty", "sleep", "150"]) as parent:
        try:
            wid = until(lambda: visible("kitty"))[0]
            until(lambda: call("xdotool", "getactivewindow") == wid)
            key("super+e")
            manager = until(lambda: visible("zdwm-files"))[0]
            time.sleep(0.5)
            before = [geometry(wid), geometry(manager)]
            assert all(g[2] < width * 0.6 for g in before), before

            def open_picker(kind, name="", cwd=folder):
                count = len(visible("zdwm-yazi-picker"))
                proc = sp.Popen(
                    [sys.executable, "-c", CLIENT, kind, wid, cwd, name],
                    cwd=root,
                    text=True,
                    stdout=sp.PIPE,
                )
                until(lambda: len(visible("zdwm-yazi-picker")) == count + 1)
                until(lambda: len(list(runtime.glob("zdwm-picker-*/ready"))) == count + 1)
                time.sleep(0.27)
                picker = call("xdotool", "getactivewindow")
                assert picker in visible("zdwm-yazi-picker")
                assert hex(int(wid)) in call("xprop", "-id", picker, "WM_TRANSIENT_FOR")
                b = model.load()["border_width"] * 2
                bar = model.load()["bar_height"]
                cfg = model.load()
                w = width * cfg["picker_width"] // 100
                h = (height - bar) * cfg["picker_height"] // 100
                x, y = (width - w) // 2, bar + (height - bar - h) // 2
                if not cfg["picker_center"]:
                    x, y = 0, bar
                assert geometry(picker) == [x, y, w - b, h - b], geometry(picker)
                assert [geometry(wid), geometry(manager)] == before
                return proc

            files = [folder / "A #%.txt", folder / "محاضرة ٢ – café.txt"]
            for path in files:
                path.write_text("test")
            proc = open_picker("single")
            # Focus the other tile and check actual stacking in the overlap.
            key("super+j")
            assert call("xdotool", "getactivewindow") == manager
            call("xdotool", "mousemove", str(width // 3), str(height // 2))
            assert "WINDOW=" + manager in call("xdotool", "getmouselocation", "--shell")
            key("super+k")
            assert call("xdotool", "getactivewindow") in visible("zdwm-yazi-picker")
            key("ctrl+a", "End", "Return")
            response(proc, paths=files[1:])
            assert call("xdotool", "getactivewindow") == wid
            proc = open_picker("multiple")
            key("space", "space", "ctrl+Return")
            response(proc, paths=files)
            proc = open_picker("filter")
            key("Return")
            assert response(proc, paths=files[:1])["current_filter"][0] == "Text"
            proc = open_picker("save", "مسودة 2.txt")
            key("ctrl+Return", "Return")
            response(proc, paths=[folder / "مسودة 2.txt"])
            assert not (folder / "مسودة 2.txt").exists()
            proc = open_picker("save", files[0].name)
            key("ctrl+Return", "Return", "n")
            assert proc.poll() is None
            key("ctrl+Return", "Return", "y")
            response(proc, paths=files[:1])
            assert files[0].read_text() == "test"
            dirs = [folder / "A", folder / "B"]
            for sub in dirs:
                sub.mkdir()
            proc = open_picker("folder")
            key("Return", "ctrl+Return")
            response(proc, paths=dirs[:1])
            proc = open_picker("folders")
            key("ctrl+a", "ctrl+Return")
            response(proc, paths=dirs)
            proc = open_picker("multiple")
            key("ctrl+a", "ctrl+Return")
            response(proc, paths=files)
            first = open_picker("single", cwd=dirs[0])
            second = open_picker("folder", cwd=dirs[1])
            assert len(list(runtime.glob("zdwm-picker-*"))) == 2
            key("ctrl+Return")
            response(second, paths=dirs[1:])
            key("super+j")
            until(lambda: call("xdotool", "getactivewindow") in visible("zdwm-yazi-picker"))
            key("Escape")
            response(first, 1)
            proc = open_picker("folder")
            key("super+q")
            response(proc, 1)
            proc = open_picker("multiple")
            key("End", "space", "Escape")
            response(proc, 1)
            proc = open_picker("single")
            picker = call("xdotool", "getactivewindow")
            os.kill(int(call("xdotool", "getwindowpid", picker)), signal.SIGKILL)
            response(proc, 1)
            assert not list(runtime.glob("zdwm-picker-*"))
            assert [geometry(wid), geometry(manager)] == before
            # A client can withdraw its own request while Kitty is still open.
            bus = Gio.bus_get_sync(Gio.BusType.SESSION)
            (handle,) = bus.call_sync(
                DESKTOP,
                OBJECT,
                PUBLIC,
                "OpenFile",
                V("(ssa{sv})", ("", "Withdrawal", {})),
                None,
                Gio.DBusCallFlags.NONE,
                5000,
                None,
            ).unpack()
            until(lambda: list(runtime.glob("zdwm-picker-*/ready")))
            bus.call_sync(
                DESKTOP,
                handle,
                "org.freedesktop.portal.Request",
                "Close",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                5000,
                None,
            )
            until(
                lambda: not list(runtime.glob("zdwm-picker-*")) and not visible("zdwm-yazi-picker")
            )
            cfg = model.load()
            store.apply(dict(cfg, picker_width=54, picker_height=58, picker_center=False))
            proc = open_picker("folder")
            key("Escape")
            response(proc, 1)
            store.apply(cfg)
            # Graphical rollback also works before the next login.
            call("zdwm", "picker", "restore")
            proc = sp.Popen(["zdwm", "picker", "single", wid], stdout=sp.PIPE, text=True)
            until(lambda: visible("Xdg-desktop-portal-gtk"))
            time.sleep(0.8)
            assert call("xdotool", "getactivewindow") in visible("Xdg-desktop-portal-gtk")
            target = folder / "fallback.txt"
            target.touch()
            key("ctrl+l")
            call("xdotool", "type", "--delay", "12", str(target))
            time.sleep(0.5)
            key("Return")
            assert "Selected 1" in proc.communicate(timeout=6)[0]
            call("zdwm", "picker", "enable")
            public = call(
                "gdbus",
                "introspect",
                "--session",
                "--dest",
                "org.freedesktop.portal.Desktop",
                "--object-path",
                "/org/freedesktop/portal/desktop",
            )
            # GTK provides the required portals. Capture interfaces depend on
            # an additional backend, such as KDE, installed by the user.
            data = os.getenv("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
            providers = [
                path.read_text()
                for base in [model.DATA.parent, *map(Path, data.split(":"))]
                for path in (base / "xdg-desktop-portal/portals").glob("*.portal")
            ]
            for name in ("Settings", "Print", "Notification", "Screenshot", "ScreenCast"):
                if name in ("Screenshot", "ScreenCast") and not any(
                    "org.freedesktop.impl.portal." + name in text for text in providers
                ):
                    print(f"{name} unavailable without a capture backend")
                    continue
                assert "org.freedesktop.portal." + name in public, name
            print(f"Portal passed {width}x{height} · requests, rollback, focus and geometry")
        finally:
            parent.terminate()


def monitors(folder):
    """A tile on the first monitor has focus when a second-monitor app calls."""
    with sp.Popen(["kitty", "--class", "test-parent", "sleep", "30"]) as parent:
        try:
            wid = until(lambda: visible("test-parent"))[0]
            until(lambda: call("xdotool", "getactivewindow") == wid)
            key("super+shift+period")
            original = geometry(wid)
            assert original[0] >= 1600, original
            with sp.Popen(["kitty", "--class", "test-other", "sleep", "30"]) as other:
                try:
                    unrelated = until(lambda: visible("test-other"))[0]
                    until(lambda: call("xdotool", "getactivewindow") == unrelated)
                    assert geometry(unrelated)[0] < 1600
                    proc = sp.Popen(
                        [sys.executable, "-c", CLIENT, "single", wid, folder, ""],
                        cwd=root,
                        text=True,
                        stdout=sp.PIPE,
                    )
                    picker = until(lambda: visible("zdwm-yazi-picker"))[0]
                    until(lambda: list(runtime.glob("zdwm-picker-*/ready")))
                    until(lambda: call("xdotool", "getactivewindow") == picker)
                    # 1100 × 750 monitor at x=1600, 32px bar and 2px border.
                    assert geometry(picker) == [1765, 158, 766, 462], geometry(picker)
                    key("Escape")
                    response(proc, 1)
                    assert call("xdotool", "getactivewindow") == wid
                    assert geometry(wid) == original
                    print("Two monitors passed · parent monitor and focus")
                finally:
                    other.terminate()
        finally:
            parent.terminate()


def main():
    multi = "--monitors" in sys.argv
    cfg = model.load()
    store.apply(
        dict(
            cfg,
            picker_enabled=True,
            picker_width=70,
            picker_height=65,
            picker_center=True,
            follow_mouse=not multi,
            files="zdwm-files",
            layout="Tile",
            border_width=2,
            bar_height=32,
            master_percent=55,
        )
    )
    with (
        tempfile.TemporaryDirectory(dir=Path.home()) as tmp,
        sp.Popen(["zdwm", "session", "--preview"]) as session,
    ):
        try:
            until(lambda: store.revision() in call("xprop", "-root", "_ZDWM_REVISION"))
            os.environ["ZDWM_SOCKET"] = str(next(runtime.glob("zdwm-*/control")))
            if multi:
                monitors(Path(tmp))
            else:
                exercise(Path(tmp))
        finally:
            if os.environ.get("ZDWM_SOCKET"):
                store.contact("logout")
            else:
                session.terminate()


if __name__ == "__main__":
    main()
