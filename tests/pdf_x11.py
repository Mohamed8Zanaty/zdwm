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

from zdwm.pdf_editor import current, reader  # noqa: E402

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
    key("Tab", "F8")
    editor = wait(lambda: window("— Annotate$"))[-1]
    focus(editor)
    frame(editor, "ready")
    xy = dict(line.split("=") for line in x("getwindowgeometry", "--shell", editor).splitlines())
    offx, offy = int(xy["X"]) + 11, int(xy["Y"]) + 40
    scale = (int(xy["WIDTH"]) - 22) / 600

    def point(a, b):
        return (int(offx + scale * a), int(offy + scale * b))

    for tool, y in (("h", 111), ("u", 138), ("s", 165)):
        key(tool)
        drag(*point(49, y), *point(233, y + 3))
    key("p", "bracketright")
    for a, b, c, d in [(325, 153, 351, 176), (351, 176, 410, 109), (319, 187, 416, 187)]:
        drag(*point(a, b), *point(c, d))
    key("e")
    x("mousemove", *point(370, 187), "click", 1)
    key("ctrl+z", "t")
    x("mousemove", *point(255, 249), "click", 1)
    dialog = wait(lambda: window("^Text note$"))[-1]
    focus(dialog)
    x("type", "--delay", 20, "Meet here at sunrise")
    key("Return")
    focus(editor)
    key("ctrl+z", "ctrl+shift+z", "Tab", "Tab")
    assert "•" in x("getwindowname", editor)
    frame(editor, "annotations")
    for theme in ("arctic-frost", "amethyst-dream", "desert-bloom", "emerald-midnight"):
        sp.run(["zdwm", "theme", "apply", theme], check=True, stdout=sp.DEVNULL)
        time.sleep(0.19)
        assert page() == 1 and "•" in x("getwindowname", editor)
        pix = frame(editor, theme)
        print("Palette", theme, color(pix, 2, 2), flush=True)
    focus(editor)
    key("F8")
    focus(wait(lambda: window("^Unsaved annotations$"))[-1])
    key("Escape")
    focus(editor)
    assert "•" in x("getwindowname", editor)
    key("ctrl+s")
    wait(lambda: "•" not in x("getwindowname", editor))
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
    key("F8")
    wait(lambda: not window("— Annotate$"))
    focus(win)
    assert current(reader(other)) == (special, 0) and page() == 1
    after = frame(win, "after")
    assert before.get_pixels() != after.get_pixels()
    key("q")
    wait(lambda: not find(path))
    name, win = launch(path, "gio", "open", "--")
    assert page() == 1
    reopened = frame(win, "reopened")
    assert color(reopened, 80, 141) != color(before, 80, 141)
    assert color(reopened, 480, 248) == color(after, 480, 248) != "ffffff"
    key("q")
    focus(second)
    key("q")
    print("PDF X11 round trip passed", flush=True)


if __name__ == "__main__":
    exercise()
