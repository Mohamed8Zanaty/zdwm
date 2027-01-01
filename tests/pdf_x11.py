"""Exercise the installed F8 workflow on the private X server in tests/x11.sh."""

import os
import shutil
import subprocess as sp
import sys
import time
from pathlib import Path

import gi
import pikepdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_pdf import fixture  # noqa: E402

from zdwm.render import PALETTES  # noqa: E402

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio  # noqa: E402

home = Path.home()
assert os.getenv("ZDWM_PDF_TEST_HOME") == str(home) and str(home).startswith("/tmp/")
root = Gdk.get_default_root_window()


def wait(check):
    for _ in range(100):
        value = check()
        if value:
            return value
        time.sleep(0.06)
    raise AssertionError(f"Timed out at line {check.__code__.co_firstlineno}")


def x(*args):
    return sp.run(
        ["xdotool", *map(str, args)], capture_output=True, text=True, timeout=5
    ).stdout.strip()


def key(*keys):
    x("key", "--delay", 55, *keys)
    time.sleep(0.17)


def window(name):
    return x("search", "--onlyvisible", "--name", name).splitlines()


def focus(w):
    x("windowfocus", w)
    time.sleep(0.08)
    assert x("getwindowfocus") == str(w)


def drag(x1, y1, x2, y2):
    x(
        "mousemove",
        x1,
        y1,
        "mousedown",
        1,
        "sleep",
        0.06,
        "mousemove",
        x2,
        y2,
        "sleep",
        0.06,
        "mouseup",
        1,
    )
    time.sleep(0.12)


def frame(w, save=None):
    time.sleep(0.18)
    g = dict(line.split("=") for line in x("getwindowgeometry", "--shell", w).splitlines())
    pix = Gdk.pixbuf_get_from_window(root, *(int(g[k]) for k in ("X", "Y", "WIDTH", "HEIGHT")))
    if save and os.getenv("ZDWM_PDF_SHOTS"):
        pix.savev(str(Path(os.environ["ZDWM_PDF_SHOTS"]) / (save + ".png")), "png", [], [])
    return pix


def color(pix, xpos, ypos):
    i = ypos * pix.get_rowstride() + xpos * pix.get_n_channels()
    return pix.get_pixels()[i : i + 3].hex()


def reader(name):
    return Gio.DBusProxy.new_for_bus_sync(
        Gio.BusType.SESSION,
        Gio.DBusProxyFlags.DO_NOT_AUTO_START,
        None,
        name,
        "/org/pwmt/zathura",
        "org.pwmt.zathura",
        None,
    )


def current(proxy):
    item = proxy.get_cached_property("filename")
    if not item:
        raise ValueError("Window has no PDF")
    return Path(item.unpack()), proxy.get_cached_property("pagenumber").unpack()


def find(path):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    names = bus.call_sync(
        "org.freedesktop.DBus",
        "/org/freedesktop/DBus",
        "org.freedesktop.DBus",
        "ListNames",
        None,
        None,
        0,
        1200,
        None,
    ).unpack()[0]
    for name in names:
        if name.startswith("org.pwmt.zathura.PID-"):
            try:
                if current(reader(name))[0] == path:
                    return name
            except ValueError:
                pass


def launch(path, *cmd):
    sp.Popen([*cmd, path])
    name = wait(lambda: find(path))
    w = wait(lambda: x("search", "--onlyvisible", "--pid", name.split("-")[-1])).splitlines()[-1]
    focus(w)
    return name, w


def exercise():
    path = home / "Field notebook.pdf"
    assert (
        sp.check_output(["xdg-mime", "query", "default", "application/pdf"], text=True).strip()
        == "zdwm-zathura.desktop"
    )
    fixture(path)
    special = home / "- sample (Δ) 'copy' \" ملف.pdf"
    shutil.copyfile(path, special)
    other, second = launch(special, "gio", "open", "--")
    name, win = launch(path, "xdg-open")
    assert name != other

    def page():
        return current(reader(name))[1]

    key("g", "g")
    key("shift+g")
    assert page() == 5
    key("2", "shift+g")
    assert page() == 1
    before = frame(win, "reading")
    print(
        "Reader geometry and status color",
        before.get_width(),
        before.get_height(),
        color(before, 3, before.get_height() - 2),
        flush=True,
    )
    drag(65, 149, 315, 154)
    assert b"Follow the river" in sp.check_output(
        ["xclip", "-selection", "clipboard", "-o"], timeout=3
    )
    key("Escape")
    key("ctrl+r")
    dark = frame(win, "dark")
    assert color(before, 100, 40) != color(dark, 100, 40)
    assert color(before, 670, 255) == color(dark, 670, 255)
    key("ctrl+r", "Tab")
    frame(win, "contents")

    key("Tab", "g", "g")
    original = path.read_bytes()

    def view(pix):
        return pix.new_subpixbuf(0, 75, 800, 445).copy().get_pixels()

    def geometry():
        return x("getwindowgeometry", "--shell", win)

    def windows():
        return sorted(x("search", "--onlyvisible", "--pid", name.split("-")[-1]).splitlines())

    key("1", "5", "0", "equal", "3", "shift+g", *(["j"] * 9))
    assert page() == 2
    zoomed = frame(win, "zoom")
    ids, location = windows(), geometry()
    assert ids == [win]
    key("F8")
    time.sleep(0.3)
    ready = frame(win, "ready")
    assert windows() == ids and location == geometry() and page() == 2
    assert view(zoomed) == view(ready)
    print("Same page 3 viewport at 150%, XID", win, location, flush=True)
    key("p")
    drag(205, 265, 320, 208)
    key("h")
    drag(126, 171, 382, 195)
    marked = frame(win, "scan")
    assert view(marked) != view(zoomed)
    key("F8")
    assert view(frame(win)) == view(marked) and path.read_bytes() == original and windows() == ids
    key("F8", "ctrl+z", "ctrl+z")
    assert view(frame(win)) == view(zoomed)
    key("ctrl+shift+z", "ctrl+shift+z")
    assert view(frame(win)) == view(marked)
    key("s")
    x("keydown", "ctrl", "click", 4, "keyup", "ctrl")
    key("minus", "F8", "s", "2", "shift+g", "F8")
    assert page() == 1
    for tool, y in (("h", 111), ("u", 138), ("s", 165)):
        key(tool)
        drag(66, int(y * 4 / 3), 310, int(y * 4 / 3) + 4)
    key("p", "bracketright")
    for a, b, c, d in [(435, 203, 468, 235), (468, 235, 547, 145), (425, 249, 555, 249)]:
        drag(a, b, c, d)
    key("e")
    x("mousemove", 495, 249, "click", 1)
    key("ctrl+z", "t")
    x("mousemove", 340, 332, "click", 1)
    time.sleep(0.18)
    x("type", "--delay", 16, "Meet here at sunrise")
    key("Return", "ctrl+z", "ctrl+shift+z", "Tab", "Tab")
    marked = frame(win, "annotations")
    key("v")
    x("mousemove", 480, 249, "click", 1)
    key("c")
    key("ctrl+a")
    x("type", "--delay", 15, "#DD4433")
    key("Return", "Escape")
    assert color(frame(win), 480, 249) == "dd4433"
    key("v")
    x("mousemove", 480, 249, "click", 1)
    key("Delete")
    assert color(frame(win), 480, 249) == "ffffff"
    key("ctrl+z", "ctrl+z", "t")
    assert view(frame(win)) == view(marked)
    assert page() == 1 and windows() == ids
    for theme in ("arctic-frost", "amethyst-dream", "desert-bloom", "emerald-midnight"):
        sp.run(["zdwm", "theme", "apply", theme], check=True, stdout=sp.DEVNULL)
        pix = frame(win, theme)
        assert page() == 1 and windows() == ids and view(pix) == view(marked)
        assert color(pix, 400, 15) == PALETTES[theme]["surface"][1:].lower()
        print("Palette", theme, color(pix, 400, 15), flush=True)

    def rss():
        return int(
            (Path("/proc") / name.split("-")[-1] / "status")
            .read_text()
            .split("VmRSS:")[1]
            .split()[0]
        )

    start = rss()
    key(*(["F8"] * 20))
    print("RSS KiB before and after 20 toggles", start, rss(), flush=True)
    assert windows() == ids and geometry() == location and view(frame(win)) == view(marked)
    assert path.read_bytes() == original
    key("F8", "q")
    confirm("Escape")
    focus(win)
    assert path.read_bytes() == original and view(frame(win)) == view(marked)
    key("ctrl+s")
    wait(lambda: path.read_bytes() != original)
    assert windows() == ids and page() == 1
    with pikepdf.open(path) as pdf:
        types = [str(a.Subtype) for a in pdf.pages[1].Annots]
        print("Saved", types, flush=True)
        assert types == [
            "/Link",
            "/Highlight",
            "/Underline",
            "/StrikeOut",
            "/Ink",
            "/Ink",
            "/Ink",
            "/FreeText",
        ]
        assert pdf.pages[1].Annots[-1].Contents == "Meet here at sunrise"
        assert pdf.pages[1].get_images() and len(pdf.pages) == 6
        assert [str(a.Subtype) for a in pdf.pages[2].Annots] == ["/Ink", "/Highlight"]
    sp.run(
        [
            "pdftoppm",
            "-f",
            "2",
            "-l",
            "2",
            "-singlefile",
            "-scale-to-x",
            "800",
            "-scale-to-y",
            "987",
            "-png",
            path,
            home / "cross",
        ],
        check=True,
    )
    from gi.repository import GdkPixbuf

    cross = GdkPixbuf.Pixbuf.new_from_file(str(home / "cross.png"))
    assert color(cross, 480, 249) != "ffffff"
    assert current(reader(other)) == (special, 0)
    key("q")
    wait(lambda: not find(path))
    name, win = launch(path, "gio", "open", "--")
    assert page() == 1
    reopened = frame(win, "reopened")
    assert color(reopened, 80, 141) != color(before, 80, 141)
    assert color(reopened, 480, 249) != "ffffff"
    key("F8", "e")
    x("mousemove", 480, 249, "click", 1)
    erased = frame(win, "erased")
    assert color(erased, 480, 249) == "ffffff"
    key("ctrl+z")
    assert color(frame(win), 480, 249) != "ffffff"
    key("q")
    wait(lambda: not find(path))
    focus(second)
    key("q")
    print("PDF X11 round trip passed", flush=True)


def confirm(action, recovery=False):
    title = "^Restore pending" if recovery else "^Save changes to"
    dialog = wait(lambda: window(title))[-1]
    focus(dialog)
    if action == "Escape":
        key("Escape")
    elif recovery:
        count = {"Restore": 2, "Discard": 1, "Later": 0}[action]
        key(*(["shift+Tab"] * count + ["Return"]))
    else:
        palette = PALETTES["emerald-midnight"]
        fills = dict(Save=palette["ansi"][2], Discard=palette["error"], Cancel=palette["secondary"])
        geometry = x("getwindowgeometry", "--shell", dialog)
        for label in fills:
            if label != "Save":
                key("Tab")
            shot = frame(dialog, "focus-" + label.lower())
            assert x("getwindowgeometry", "--shell", dialog) == geometry
            # The window manager's frame can use the same green as Save.
            inside = shot.new_subpixbuf(8, 8, shot.get_width() - 16, shot.get_height() - 16)
            pixels = inside.copy().get_pixels()
            active = [
                name for name, fill in fills.items() if pixels.count(bytes.fromhex(fill[1:])) > 500
            ]
            assert active == [label], (label, active)
            if label == action:
                break
        key("Return")
    wait(lambda: not window(title))


def lifecycle():
    path = home / "Practice.pdf"
    fixture(path)
    original = path.read_bytes()
    recovery = home / ".local/state/zdwm/pdf/recovery"

    def journals():
        return list(recovery.glob("*/*.json"))

    wm = sp.Popen(["zdwm", "session", "--preview"])
    wait(lambda: " = " in sp.check_output(["xprop", "-root", "_ZDWM_REVISION"], text=True))
    name, win = launch(path, "zdwm-zathura")
    location = x("getwindowgeometry", "--shell", win)
    key("g", "g", "F8", "p")
    assert x("getwindowgeometry", "--shell", win) == location
    key("F11")
    assert "_NET_WM_STATE_FULLSCREEN" in sp.check_output(
        ["xprop", "-id", win, "_NET_WM_STATE"], text=True
    )
    key("F8", "F8", "F11")
    assert x("getwindowgeometry", "--shell", win) == location
    drag(110, 320, 275, 410)
    wait(journals)
    shot = frame(win, "pending")
    key("ctrl+q")
    confirm("Cancel")
    focus(win)
    assert frame(win).get_pixels() == shot.get_pixels()
    key("super+q")
    dialog = wait(lambda: window("^Save changes"))[-1]
    focus(dialog)
    key("super+q")
    wait(lambda: not window("^Save changes"))
    focus(win)
    assert frame(win).get_pixels() == shot.get_pixels()
    key("super+q")
    confirm("Discard")
    wait(lambda: not find(path))
    assert original == path.read_bytes() and not journals()
    from zdwm.store import contact

    os.environ["ZDWM_SOCKET"] = str(
        next(Path(os.environ["XDG_RUNTIME_DIR"]).glob("zdwm-*/control"))
    )
    contact("logout")
    wm.wait(timeout=6)
    del os.environ["ZDWM_SOCKET"]
    sp.run(
        ["xprop", "-root", "-remove", "_NET_SUPPORTING_WM_CHECK", "-remove", "_ZDWM_REVISION"],
        check=True,
    )
    print("Tiled, fullscreen, Ctrl+Q, WM_DELETE, cancel and discard passed", flush=True)

    name, win = launch(path, "zdwm-zathura")
    key("F8", "p")
    drag(110, 320, 275, 410)
    wait(journals)
    key("q")
    confirm("Save")
    wait(lambda: not find(path))
    assert original != path.read_bytes() and not journals()
    print("Save on close passed", flush=True)

    path = home / "Recovery.pdf"
    fixture(path)
    original = path.read_bytes()
    proc = sp.Popen(["zdwm-zathura", path])
    name = wait(lambda: find(path))
    assert name == f"org.pwmt.zathura.PID-{proc.pid}"
    win = wait(lambda: x("search", "--onlyvisible", "--pid", proc.pid)).splitlines()[-1]
    focus(win)
    key("F8", "p", "bracketright")
    drag(210, 325, 395, 355)
    key("F8")
    wait(journals)
    pending = frame(win, "before-crash")
    proc.kill()
    proc.wait(timeout=5)
    assert original == path.read_bytes()
    sp.Popen(["zdwm-zathura", path])
    confirm("Restore", True)
    name = wait(lambda: find(path))
    win = wait(lambda: x("search", "--onlyvisible", "--pid", name.split("-")[-1])).splitlines()[-1]
    focus(win)
    restored = frame(win, "restored")
    assert color(restored, 301, 340) == color(pending, 301, 340) != "ffffff"
    assert original == path.read_bytes()
    key("ctrl+s")
    wait(lambda: not journals())
    with pikepdf.open(path) as pdf:
        assert str(pdf.pages[0].Annots[-1].Subtype) == "/Ink"
    key("q")
    wait(lambda: not find(path))
    print("Isolated crash, restore, save and cleanup passed", flush=True)

    path = home / "Concurrent.pdf"
    fixture(path)
    name, win = launch(path, "zdwm-zathura")
    key("F8", "p")
    drag(120, 310, 350, 390)
    wait(journals)
    replacement = home / "External.pdf"
    fixture(replacement)
    replacement.replace(path)
    external = path.read_bytes()
    time.sleep(0.55)
    key("q")
    confirm("Save")
    focus(win)
    assert path.read_bytes() == external and journals() and find(path)
    key("q")
    confirm("Discard")
    wait(lambda: not find(path))
    assert not journals()
    print("External replacement and failed save preserve pending edits", flush=True)

    name, win = launch(path, "zdwm-zathura")
    target = home / "Next.pdf"
    fixture(target)
    key("F8", "t")
    x("mousemove", 230, 320, "click", 1)
    time.sleep(0.15)
    x("type", "--delay", 15, "F8 draft")
    key("F8")
    for choice in ("Cancel", "Save"):
        with sp.Popen(
            [
                "gdbus",
                "call",
                "--session",
                "--dest",
                name,
                "--object-path",
                "/org/pwmt/zathura",
                "--method",
                "org.pwmt.zathura.OpenDocument",
                str(target),
                "",
                "0",
            ],
            stdout=sp.PIPE,
        ) as client:
            confirm(choice)
            result = client.communicate(timeout=5)[0]
            assert (b"true" in result) == (choice == "Save")
            wait(lambda choice=choice: find(path if choice == "Cancel" else target) == name)
    with pikepdf.open(path) as doc:
        assert str(doc.pages[0].Annots[-1].Contents) == "F8 draft"
    focus(win)
    key("F8")
    x("windowsize", win, 480, 520)
    frame(win, "compact")
    key("q")
    wait(lambda: not find(target))
    print("Same-window replacement, note handoff and narrow toolbar passed", flush=True)


if __name__ == "__main__":
    exercise()
    lifecycle()
