"""Exercise the installed native toolbar on the isolated server from x11.sh."""

import math
import subprocess as sp
import time
import tomllib

import pikepdf
from pdf_x11 import color, current, drag, find, frame, home, key, launch, reader, wait, x
from test_pdf import fixture

preferences = home / ".config/zdwm/pdf-tools.toml"


def settings():
    return tomllib.loads(preferences.read_text()) if preferences.exists() else {}


def click(px, py=34, button=1):
    x("mousemove", px, py, "click", button)
    time.sleep(0.18)


def enter(hex_color):
    key("ctrl+a")
    x("type", "--delay", 12, hex_color)
    key("Return")


def swatch(win, rgb):
    shot = frame(win)
    matching = [i for i in range(10, 790) if color(shot, i, 34) == rgb[1:]]
    assert len(matching) >= 12, rgb
    return (matching[0] + matching[-1]) // 2


def palettes():
    path = home / "Brush colors.pdf"
    fixture(path)
    original = path.read_bytes()
    _, win = launch(path, "zdwm-zathura")
    key("F8", "p")
    time.sleep(0.42)
    geom = x("getwindowgeometry", "--shell", win)
    defaults = ["#e95757", "#4285ed", "#21b980"]
    centers = [swatch(win, c) for c in defaults]
    assert centers[0] < centers[1] < centers[2]
    for i, (px, rgb) in enumerate(zip(centers, defaults)):
        click(px)
        drag(105, 320 + 30 * i, 498, 320 + 30 * i)
        assert color(frame(win), 295, 320 + 30 * i) == rgb[1:]
    key("2", "bracketleft")
    for previous, rgb in ((defaults[2], "#ab52ff"), ("#ab52ff", "#ff7600")):
        click(swatch(win, previous) + 30)
        enter(rgb)
        wait(lambda rgb=rgb: settings().get("Ink", {}).get("color") == rgb)
    key("5")
    frame(win, "pinned")
    drag(swatch(win, defaults[0]), 34, swatch(win, "#ab52ff"), 34)
    wait(lambda: settings()["Ink"]["pins"][0] == defaults[1])
    px = swatch(win, "#ab52ff")
    click(px, 34, 3)
    frame(win, "palette-menu")
    click(px, 85)
    enter("#7a41ed")
    wait(lambda: "#7a41ed" in settings()["Ink"]["pins"])
    px = swatch(win, "#ff7600")
    click(px, 34, 3)
    click(px, 118)
    wait(lambda: len(settings()["Ink"]["pins"]) == 4)
    key("1", "h", "3", "bracketright")
    wait(lambda: settings().get("Highlight", {}).get("width") == 16)
    assert settings()["Highlight"]["color"] == "#ff80b4"
    assert settings()["Ink"]["width"] == 2 and settings()["Ink"]["color"] == defaults[1]
    x("keydown", "Shift_L")
    drag(160, 422, 620, 422)
    x("keyup", "Shift_L")
    key("p")
    for theme in ("arctic-frost", "amethyst-dream", "desert-bloom", "emerald-midnight"):
        sp.run(["zdwm", "theme", "apply", theme], check=True, stdout=sp.DEVNULL)
        assert swatch(win, "#7a41ed") > 0
    assert path.read_bytes() == original and x("getwindowgeometry", "--shell", win) == geom
    key("ctrl+s")
    wait(lambda: path.read_bytes() != original)
    with pikepdf.open(path) as pdf:
        ink = [a for a in pdf.pages[0].Annots if str(a.Subtype) == "/Ink"]
        assert len(ink) == 4 and int(ink[-1].BS.W) == 16 and float(ink[-1].CA) == 0.42
    key("q")
    wait(lambda: not find(path))
    expected = [defaults[1], defaults[2], "#7a41ed", defaults[0]]
    assert settings()["Ink"]["pins"] == expected
    _, win = launch(path, "zdwm-zathura")
    key("F8")
    time.sleep(0.42)
    assert [swatch(win, c) for c in expected] == sorted(swatch(win, c) for c in expected)
    key("e", "bracketright")
    click(229, 34, 3)
    frame(win, "eraser-choices")
    click(225, 117)
    wait(lambda: settings().get("Erase", {}).get("mode") == "Object")
    drag(241, 295, 241, 452)
    for y in (320, 350, 380, 422):
        assert color(frame(win), 395, y) == "ffffff"
    key("ctrl+z")
    for y in (320, 350, 380, 422):
        assert color(frame(win), 395, y) != "ffffff"
    key("q")
    wait(lambda: not find(path))
    assert settings()["Erase"] == {"width": 26, "mode": "Object"}
    print(
        "Pinned colors, drag ordering, editing, tools, restart, themes and object eraser passed",
        flush=True,
    )


def page_pixels(pix):
    return pix.get_pixels()[80 * pix.get_rowstride() : 550 * pix.get_rowstride()]


def strokes():
    path = home / "Brush study.pdf"
    fixture(path)
    original = path.read_bytes()
    _, win = launch(path, "zdwm-zathura")
    key("F8", "p", "1")
    time.sleep(0.35)
    drag(115, 320, 665, 320)
    key("e")
    x("mousemove", 400, 270)
    before = frame(win)
    x("mousedown", 1, "sleep", 0.05, "mousemove", 400, 385)
    during = frame(win, "partial")
    assert color(during, 400, 320) == "ffffff" and color(before, 400, 320) != "ffffff"
    assert all(color(during, i, 320) != "ffffff" for i in (170, 381, 420, 620))
    x("mouseup", 1, "mousemove", 400, 270)
    key("ctrl+z")
    assert page_pixels(frame(win)) == page_pixels(before)
    key("ctrl+shift+z", "F8")
    assert path.read_bytes() == original and color(frame(win), 400, 320) == "ffffff"
    key("ctrl+s")
    wait(lambda: path.read_bytes() != original)
    with pikepdf.open(path) as pdf:
        assert len(pdf.pages) == 6 and pdf.pages[0].get_images()
        assert [str(a.Subtype) for a in pdf.pages[0].Annots] == ["/Link", "/Text", "/Ink", "/Ink"]
    sp.run(
        [
            "pdftoppm",
            "-f",
            "1",
            "-l",
            "1",
            "-singlefile",
            "-scale-to-x",
            "800",
            "-scale-to-y",
            "987",
            "-png",
            path,
            home / "cut",
        ],
        check=True,
    )
    from gi.repository import GdkPixbuf

    pix = GdkPixbuf.Pixbuf.new_from_file(str(home / "cut.png"))
    assert color(pix, 400, 320) == "ffffff" and color(pix, 285, 320) != "ffffff"
    key("F8", "ctrl+z")
    assert color(frame(win), 400, 320) != "ffffff"
    key("ctrl+shift+z", "q")
    wait(lambda: not find(path))
    _, win = launch(path, "zdwm-zathura")
    shot = frame(win)
    assert color(shot, 400, 320) == "ffffff" and color(shot, 281, 320) != "ffffff"
    key("F8", "e")
    time.sleep(0.4)
    drag(250, 290, 250, 365)
    shot = frame(win, "recut")
    assert color(shot, 250, 320) == "ffffff" and color(shot, 185, 320) != "ffffff"
    key("ctrl+z", "p", "2")
    for y in (366, 416, 470):
        drag(90, y, 682, y)
    args = ["mousemove", 476, 405, "mousedown", 1]
    for i in range(1, 49):
        angle = math.tau * i / 48
        args.extend(
            (
                "mousemove",
                round(392 + 84 * math.cos(angle)),
                round(405 + 84 * math.sin(angle)),
                "sleep",
                0.01,
            )
        )
    x(*args, "mouseup", 1)
    key("e")
    x("mousemove", 420, 290)
    original_frame = frame(win)
    drag(420, 290, 420, 525)
    cut = frame(win, "continuous")
    for y in (366, 416, 470):
        assert color(cut, 420, y) == "ffffff" and color(cut, 200, y) != "ffffff"
    x("mousemove", 420, 290)
    key("ctrl+z")
    assert page_pixels(frame(win)) == page_pixels(original_frame)
    key("ctrl+shift+z", "ctrl+s")
    time.sleep(0.5)
    key("q")
    wait(lambda: not find(path))
    print(
        "Continuous partial erasure, undo across save and independent rendering passed", flush=True
    )


def zoom():
    path = home / "Zoom and rotation.pdf"
    fixture(path)
    name, win = launch(path, "zdwm-zathura")
    for level, page in [(50, 1), (100, 1), (150, 1), (200, 1), (400, 1), (100, 4)]:
        key(*str(level), "equal", str(page), "shift+g", "F8", "p", "1")
        time.sleep(0.32)
        assert current(reader(name))[1] == page - 1
        base = frame(win)
        drag(280, 355, 520, 355)
        key("e")
        x("mousemove", 400, 307)
        rim = frame(win)
        assert color(rim, 388, 307) != color(base, 388, 307)
        drag(400, 290, 400, 406)
        shot = frame(win, "zoom-" + str(level) + "-" + str(page))
        assert color(shot, 400, 355) == color(base, 400, 355)
        assert all(color(shot, i, 355) != color(base, i, 355) for i in (365, 385, 415, 435))
        assert all(color(shot, i, 355) == color(base, i, 355) for i in (391, 409))
        key("ctrl+z", "ctrl+z", "F8")
        print("Eraser alignment passed", level, page, flush=True)
    key("q")
    wait(lambda: not find(path))


def overflow():
    """A resized viewport must reveal an already selected off-screen swatch."""
    import tomli_w

    path = home / "Long palette.pdf"
    fixture(path)
    original = path.read_bytes()
    pins = [
        "#e95757",
        "#4285ed",
        "#21b980",
        "#b685ed",
        "#fe982e",
        "#ffdae6",
        "#111111",
        "#ffffff",
        "#ff11aa",
        "#2266dd",
        "#07073f",
        "#cdecde",
        "#ba0ac3",
        "#465577",
        "#ffcc00",
        "#631152",
    ]
    preferences.write_text(tomli_w.dumps({"Ink": {"pins": pins, "color": pins[0]}}))
    _, win = launch(path, "zdwm-zathura")
    key("F8", "p")
    time.sleep(0.45)
    for i in range(1, 10):
        key(str(i))
        wait(lambda i=i: settings()["Ink"]["color"] == pins[i - 1])
    x("windowsize", win, 620, 575)
    time.sleep(0.3)
    for i in (9, 1):
        shot = frame(win)
        assert any(color(shot, j, 34) == pins[i - 1][1:] for j in range(620))
        key("1")
    key("q")
    wait(lambda: not find(path))
    assert path.read_bytes() == original
    print("Overflow, numeric shortcuts and clean close passed", flush=True)


if __name__ == "__main__":
    strokes()
    zoom()
    palettes()
    overflow()
