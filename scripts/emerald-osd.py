#!/usr/bin/env python3
"""zdwm osd panel."""

import ctypes as c
import fcntl
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zdwm import audio as mixer  # noqa: E402
from zdwm.typography import description, runtime_fonts  # noqa: E402

ACTIONS = "vol-up vol-down mute mic bright-up bright-down".split()

settings = {}
if "ZDWM_GEN" in os.environ:
    settings = json.loads((Path(os.environ["ZDWM_GEN"]) / "status.json").read_text())
fonts = runtime_fonts(settings)
Int, P, S, F = c.c_int, c.c_void_p, c.c_char_p, c.c_double


def fn(lib, name, ret, *args):
    f = getattr(lib, name)
    f.argtypes = args
    f.restype = ret
    return f


C = c.CDLL("libcairo.so.2")
PANGO = c.CDLL("libpangocairo-1.0.so.0")


def layout(ctx, text, role):
    item = fn(PANGO, "pango_cairo_create_layout", P, P)(ctx)
    face = fn(PANGO, "pango_font_description_from_string", P, S)(description(fonts, role).encode())
    fn(PANGO, "pango_layout_set_font_description", None, P, P)(item, face)
    fn(PANGO, "pango_font_description_free", None, P)(face)
    fn(PANGO, "pango_layout_set_text", None, P, S, Int)(item, text.encode(), -1)
    width, height = Int(), Int()
    fn(PANGO, "pango_layout_get_pixel_size", None, P, P, P)(item, c.byref(width), c.byref(height))
    return item, width.value, height.value


def draw(ctx, kind, value, mute, level):
    def op(name, types, *values):
        fn(C, "cairo_" + name, None, P, *types)(ctx, *values)

    def path(name, *a):
        op(name, [F] * len(a), *a)

    def color(h):
        roles = dict(
            zip(
                "FF8096 00DFA2 69323E 18644E 080F0E 351D25 0B3027 E2F4EE 20352F".split(),
                "error primary error border surface elevated selection text border".split(),
            )
        )
        if settings:
            h = settings["palette"][roles[h]][1:]
        path("set_source_rgb", *[int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)])

    def box(x, y, w, h, r, fill):
        r = min(r, w / 2, h / 2)
        path("new_path")
        for i, (a, b) in enumerate(
            ((x + w - r, y + r), (x + w - r, y + h - r), (x + r, y + h - r), (x + r, y + r))
        ):
            path("arc", a, b, r, (i - 1) * math.pi / 2, i * math.pi / 2)
        path("close_path")
        color(fill)
        path("fill")

    def text(item, x, scale, ink):
        line, _, height = item
        path("save")
        color(ink)
        path("translate", x, 30 - height * scale / 2)
        path("scale", scale, scale)
        path("move_to", 0, 0)
        fn(PANGO, "pango_cairo_show_layout", None, P, P)(ctx, line)
        fn(PANGO, "g_object_unref", None, P)(line)
        path("restore")

    def line(*pts):
        path("move_to", *pts[0])
        for pt in pts[1:]:
            path("line_to", *pt)
        path("stroke")

    def arc(x, y, r, a, b):
        path("arc", x, y, r, a, b)
        path("stroke")

    op("set_operator", [Int], 1)
    path("set_source_rgba", 0, 0, 0, 0)
    path("paint")
    op("set_operator", [Int], 2)
    accent = "FF8096" if mute else "00DFA2"
    box(0, 0, 360, 84, 17, "69323E" if mute else "18644E")
    box(1, 1, 358, 82, 16, "080F0E")
    box(16, 16, 52, 52, 13, "351D25" if mute else "0B3027")
    op("set_line_cap", [Int], 1)
    op("set_line_join", [Int], 1)
    color(accent)
    path("set_line_width", 2.3)
    if kind == "Brightness":
        arc(42, 42, 6.5, 0, math.tau)
        for i in range(8):
            a = i * math.pi / 4
            line(*[(42 + r * math.cos(a), 42 + r * math.sin(a)) for r in (10.5, 13.5)])
    elif kind == "Microphone":
        box(37.5, 29, 9, 16, 4.5, accent)
        arc(42, 41, 8.5, 0, math.pi)
        line((42, 50), (42, 54))
        line((38, 54), (46, 54))
        if mute:
            line((31, 53), (53, 31))
    else:
        line((30, 38), (35, 38), (41, 32), (41, 52), (35, 46), (30, 46), (30, 38))
        if mute:
            line((46, 39), (53, 46))
            line((46, 46), (53, 39))
        else:
            for r in (7, 12):
                arc(41, 42, r, -0.73, 0.73)
    title = layout(ctx, kind, "title")
    label = layout(ctx, "MUTED" if mute else str(value) + "%", "button")
    # Keep a gap even with a wide custom face, boosted volume or a high-DPI screen.
    scale = min(1, 239 / (title[1] + label[1]), 34 / max(title[2], label[2]))
    text(title, 85, scale, "E2F4EE")
    text(label, 340 - label[1] * scale, scale, accent)
    box(85, 51, 255, 7, 3.5, "20352F")
    if level > 0:
        box(85, 51, 255 * min(level, 100) / 100, 7, 3.5, accent)


def read(action):
    if action.startswith("bright"):
        root = next(Path("/sys/class/backlight").glob("*"))
        return (
            "Brightness",
            round(
                100
                * int((root / "brightness").read_text())
                / int((root / "max_brightness").read_text())
            ),
            False,
        )
    mic = action == "mic"
    state = mixer.volume(mic)
    if state is None:
        raise RuntimeError("Audio unavailable")
    return "Microphone" if mic else "Volume", *state


def popup(events, preview=False):
    os.environ["GDK_BACKEND"] = "x11"
    g = c.CDLL("libgtk-3.so.0")

    def call(name, ret, types, *a):
        return fn(g, name, ret, *types)(*a)

    if not call("gtk_init_check", Int, [P, P], None, None):
        raise RuntimeError("Cannot open X11 display")
    w = call("gtk_window_new", P, [Int], 1)

    def setwin(name, arg):
        call("gtk_window_set_" + name, None, [P, Int], w, arg)

    setwin("accept_focus", 0)
    setwin("keep_above", 1)
    setwin("type_hint", 11)
    call("gtk_window_set_title", None, [P, S], w, b"Emerald OSD")
    call("gtk_widget_set_app_paintable", None, [P, Int], w, 1)
    screen = call("gtk_widget_get_screen", P, [P], w)
    visual = call("gdk_screen_get_rgba_visual", P, [P], screen)
    if visual:
        call("gtk_widget_set_visual", None, [P, P], w, visual)
    call("gtk_widget_set_size_request", None, [P, Int, Int], w, 360, 84)
    display = call("gdk_display_get_default", P, [])
    seat = call("gdk_display_get_default_seat", P, [P], display)
    pointer = call("gdk_seat_get_pointer", P, [P], seat)

    def position():
        x, y = Int(), Int()
        call("gdk_device_get_position", None, [P, P, P, P], pointer, None, c.byref(x), c.byref(y))
        mon = call("gdk_display_get_monitor_at_point", P, [P, Int, Int], display, x.value, y.value)
        rect = (Int * 4)()
        call("gdk_monitor_get_geometry", None, [P, P], mon, rect)
        a, b, width, height = rect
        call("gtk_window_move", None, [P, Int, Int], w, a + (width - 360) // 2, b + height - 164)

    @c.CFUNCTYPE(Int, P, P, P)
    def paint(widget, ctx, data):
        draw(ctx, *state, level)
        return 1

    call("g_signal_connect_data", c.c_ulong, [P, S, P, P, P, Int], w, b"draw", paint, None, None, 0)
    state = None
    level = 0
    end = 0
    last = None
    loop = fn(g, "gtk_main_iteration_do", Int, Int)
    while True:
        event = events()
        now = time.monotonic()
        if event != last:
            last = event
            new = event[1:]
            if state is None or new[0] != state[0]:
                level = 0
            state = new
            target = 0 if state[2] else min(state[1], 100)
            position()
            call("gtk_widget_show_all", None, [P], w)
            window = call("gtk_widget_get_window", P, [P], w)
            call("gdk_window_set_pass_through", None, [P, Int], window, 1)
            call("gdk_window_raise", None, [P], window)
            end = now + 1.25
        if now >= end:
            break
        if abs(level - target) > 0.25 or level != target:
            level = target if settings.get("reduced_motion") else level + 0.31 * (target - level)
            if abs(level - target) < 0.25:
                level = target
        if now > end - 0.14:
            call("gtk_widget_set_opacity", None, [P, F], w, max(0, (end - now) / 0.14))
        else:
            call("gtk_widget_set_opacity", None, [P, F], w, 1.0)
        call("gtk_widget_queue_draw", None, [P], w)
        while call("gtk_events_pending", Int, []):
            loop(0)
        time.sleep(0.016)
    call("gtk_widget_destroy", None, [P], w)


def show(action):
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or Path.home() / ".cache") / (
        "emerald-osd-" + hashlib.sha256(os.environ["DISPLAY"].encode()).hexdigest()[:10]
    )
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    current = runtime / "current"
    with (runtime / "mutex").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.NamedTemporaryFile(dir=runtime, mode="w", delete=False) as f:
            f.write(str(time.monotonic_ns()) + " " + action)
        os.replace(f.name, current)
        owner = (runtime / "owner").open("w")
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
    cache = {}

    def latest():
        key = current.read_text()
        if key not in cache:
            cache.clear()
            cache[key] = (key, *read(key.split()[1]))
        return cache[key]

    while True:
        popup(latest)
        with (runtime / "mutex").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if current.read_text() in cache:
                owner.close()
                return


def main(args):
    if args == ["--preview"]:
        start = time.monotonic()
        samples = [
            ("Volume", 68, False),
            ("Volume", 85, False),
            ("Brightness", 54, False),
            ("Microphone", 75, True),
        ]

        def sample():
            i = min(int((time.monotonic() - start) / 0.88), 3)
            return (i, *samples[i])

        popup(sample, True)
        return
    if args[:1] == ["--show"] and len(args) == 2 and args[1] in ACTIONS:
        return show(args[1])


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception as e:
        sys.exit(str(e))
