"""Compact brush controls for the existing annotator overlay."""

import math

import gi

from . import pdf_preferences as prefs

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402


def button(label, tip, callback):
    b = Gtk.Button(label=label, tooltip_text=tip, focusable=False)
    b.connect("clicked", lambda *_: callback())
    return b


def context(widget, choices):
    click = Gtk.GestureClick(button=3)

    def menu(*_):
        pop = Gtk.Popover()
        pop.set_parent(widget)
        pop.add_css_class("brush-menu")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        box.add_css_class("mark-panel")

        def run(action):
            pop.popdown()
            action()

        for label, action in choices():
            box.append(button(label, label, lambda fn=action: run(fn)))
        pop.set_child(box)
        pop.connect("closed", lambda p: p.unparent())
        pop.popup()

    click.connect("pressed", menu)
    widget.add_controller(click)


class BrushControls:
    def setup_brushes(self, config):
        self.prefs = prefs.Preferences(config)
        self.tool = self.prefs.values["session"]["tool"]
        self.pref_timer = 0
        self.palette_key = None
        self.row = Gtk.Box(spacing=2)
        self.port = Gtk.ScrolledWindow(propagate_natural_width=True, propagate_natural_height=True)
        self.port.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        self.port.set_child(self.row)
        self.reveal = 0
        self.reveal_timer = 0
        self.port.get_hadjustment().connect("changed", self.reveal_color)
        self.add_pin = button(
            "+", "Add color · Right-click to restore defaults", lambda: self.palette("add")
        )
        self.add_pin.add_css_class("add-pin")
        context(self.add_pin, lambda: [("Restore default colors", self.reset_colors)])
        self.mode = button("Partial ▾", "Switch eraser mode", self.switch_mode)
        context(self.buttons["Erase"], self.modes)
        self.mode.set_tooltip_text("Switch between Partial and Object erasing")
        context(self.mode, self.modes)
        self.cursor_layer = Gtk.Fixed(can_target=False, visible=False)
        self.cursor = Gtk.DrawingArea(can_target=False)
        self.cursor.set_draw_func(self.draw_cursor)
        self.cursor_layer.put(self.cursor, 0, 0)
        self.overlay.add_overlay(self.cursor_layer)
        self.motion = Gtk.EventControllerMotion()
        self.motion.connect("leave", lambda *_: self.cursor_layer.hide())
        self.view.add_controller(self.motion)
        self.brush_cursor = False

    @property
    def kind(self):
        return self.selected[2].kind if self.selected else self.tool

    @property
    def style(self):
        return self.prefs.values.get(self.kind, {})

    @property
    def width(self):
        return self.selected[2].width if self.selected else self.style.get("width", 1)

    def configure(self, kind, **updates):
        self.prefs.set(kind, **updates)
        if self.pref_timer:
            GLib.source_remove(self.pref_timer)
        self.pref_timer = GLib.timeout_add(250, self.flush_preferences)

    def flush_preferences(self):
        if self.pref_timer:
            GLib.source_remove(self.pref_timer)
            self.pref_timer = 0
        try:
            self.prefs.flush()
        except (ValueError, OSError) as exc:
            self.notify(f"Tool preferences could not be saved. {exc}")
        return False

    def modes(self):
        return [
            (name + " Eraser", lambda mode=name: self.switch_mode(mode))
            for name in ("Partial", "Object")
        ]

    def switch_mode(self, mode=None):
        if mode is None:
            mode = "Object" if self.style["mode"] == "Partial" else "Partial"
        self.configure("Erase", mode=mode)
        self.choose("Erase")

    def draw_cursor(self, area, cr, w, h):
        # The center of the two-tone rim is the mathematical brush boundary.
        cr.arc(w / 2, h / 2, self.prefs.values["Erase"]["width"] / 2, 0, math.tau)
        cr.set_source_rgba(0, 0, 0, 0.82)
        cr.set_line_width(3)
        cr.stroke_preserve()
        cr.set_source_rgba(1, 1, 1, 0.95)
        cr.set_line_width(1.25)
        cr.stroke()

    def move_cursor(self, x, y):
        pad = self.width / 2 + 3
        self.cursor_layer.move(self.cursor, x - pad, y - pad)
        self.cursor_layer.set_visible(True)

    def refresh_cursor(self):
        active = self.active and self.tool == "Erase" and not self.inline and not self.space
        if self.brush_cursor != active:
            self.view.set_cursor_from_name("none" if active else None)
            self.brush_cursor = active
        if not active:
            self.cursor_layer.hide()
            return
        side = self.width + 6
        self.cursor.set_size_request(side, side)
        self.cursor.queue_draw()
        surface = self.window.get_surface()
        device = self.window.get_display().get_default_seat().get_pointer()
        inside, x, y, _ = surface.get_device_position(device)
        hit = self.window.pick(x, y, Gtk.PickFlags.DEFAULT)
        if inside and hit and (hit == self.view or hit.is_ancestor(self.view)):
            self.move_cursor(x, y)
        else:
            self.cursor_layer.hide()

    def set_color(self, color, **values):
        if self.selected:
            self.edit(color=color, **values)
        else:
            self.configure(self.tool, color=color, **values)
        self.update()

    def select_pin(self, i):
        colors = self.style.get("pins", [])
        if 0 <= i < len(colors):
            self.set_color(colors[i])

    def reset_colors(self):
        pins = prefs.pins(self.kind)
        self.configure(self.kind, pins=pins, color=pins[0])
        self.update()

    def remove_pin(self, index):
        pins = self.style["pins"].copy()
        color = pins.pop(index)
        changes = {"pins": pins}
        if color == self.style["color"] and pins:
            changes["color"] = pins[min(index, len(pins) - 1)]
        self.configure(self.kind, **changes)
        self.update()

    def swatch(self, index, color, active):
        name = prefs.NAMES.get(color, "Custom")
        tip = f"{name} · {color.upper()}"
        if index is not None:
            tip += " · Drag to reorder · Right-click to edit"
        chip = Gtk.DrawingArea(content_width=26, content_height=26, tooltip_text=tip)
        chip.set_cursor_from_name("pointer")
        rgb = tuple(v / 255 for v in bytes.fromhex(color[1:]))

        def paint(widget, cr, w, h):
            hover = bool(widget.get_state_flags() & Gtk.StateFlags.PRELIGHT)
            cr.translate(w / 2, h / 2)
            fg = widget.get_color()
            if active or hover:
                cr.set_source_rgba(fg.red, fg.green, fg.blue, 1 if active else 0.48)
                cr.arc(0, 0, 12, 0, math.tau)
                cr.set_line_width(2 if active else 1)
                cr.stroke()
            cr.set_source_rgb(*rgb)
            cr.arc(0, 0, 9, 0, math.tau)
            cr.fill_preserve()
            cr.set_line_width(1)
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.55)
            cr.stroke()

        chip.set_draw_func(paint)
        chip.connect("state-flags-changed", lambda widget, _: widget.queue_draw())
        if index is None:
            click = Gtk.GestureClick(button=1)
            click.connect("pressed", lambda *_: self.palette())
            chip.add_controller(click)
            return chip
        context(
            chip,
            lambda: [
                ("Edit color", lambda: self.palette(index)),
                ("Remove color", lambda: self.remove_pin(index)),
                ("Restore default colors", self.reset_colors),
            ],
        )
        drag = Gtk.GestureDrag(button=1)

        def drop(gesture, dx, dy):
            chip.set_opacity(1)
            chip.set_cursor_from_name("pointer")
            pins = self.style["pins"].copy()
            step = chip.get_width() + self.row.get_spacing()
            target = max(0, min(len(pins) - 1, index + round(dx / step)))
            if abs(dy) > chip.get_height():
                return
            if target == index:
                self.select_pin(index)
            else:
                pins.insert(target, pins.pop(index))
                self.configure(self.kind, pins=pins)
                self.update()

        def moving(gesture, dx, dy):
            if abs(dx) > 6:
                chip.set_opacity(0.55)
                chip.set_cursor_from_name("grabbing")

        drag.connect("drag-update", moving)
        drag.connect("drag-end", drop)
        chip.add_controller(drag)
        return chip

    def brush_controls(self):
        self.refresh_cursor()
        erasing = self.tool == "Erase"
        self.mode.set_visible(erasing)
        if erasing:
            self.mode.set_label(self.style["mode"] + " ▾")
        enabled = self.kind in prefs.TOOLS
        self.add_pin.set_visible(enabled)
        self.port.set_visible(enabled)
        for widget in (self.minus, self.plus, self.size):
            widget.set_visible(enabled or erasing)
        self.size.set_label(str(round(self.width, 1)))
        if not enabled:
            return
        pins = self.style["pins"]
        current = self.selected[2].color.lower() if self.selected else self.style["color"]
        key = (self.kind, tuple(pins), current)
        if key == self.palette_key:
            self.reveal_color()
            return
        self.palette_key = key
        while self.row.get_first_child():
            self.row.remove(self.row.get_first_child())
        for i, color in enumerate(pins):
            self.row.append(self.swatch(i, color, color == current))
        if current not in pins:
            self.row.append(self.swatch(None, current, True))
        self.reveal = pins.index(current) if current in pins else len(pins)
        self.reveal_color()

    def reveal_color(self, *_):
        # GtkViewport finishes configuring its adjustment after "changed".
        if not self.reveal_timer:
            self.reveal_timer = GLib.idle_add(self.scroll_colors)

    def scroll_colors(self):
        self.reveal_timer = 0
        adj = self.port.get_hadjustment()
        if adj.get_page_size() > 0:
            start = self.reveal * 28
            adj.clamp_page(start, start + 26)
        return False

    def palette(self, index=None):
        if self.kind not in prefs.TOOLS:
            return
        if self.commit_note:
            self.commit_note()
        box = Gtk.Box(spacing=4)
        color = self.selected[2].color if self.selected else self.style["color"]
        if type(index) is int:
            color = self.style["pins"][index]
        entry = Gtk.Entry(text=color, max_length=7, width_chars=8)
        dialog = Gtk.ColorDialog(title="Choose a color", with_alpha=False)
        picker = Gtk.ColorDialogButton(dialog=dialog, tooltip_text="Pick a custom color")
        rgba = Gdk.RGBA()
        rgba.parse(color)
        picker.set_rgba(rgba)

        def picked(widget, _):
            c = widget.get_rgba()
            entry.set_text(
                "#%02x%02x%02x" % tuple(round(v * 255) for v in (c.red, c.green, c.blue))
            )

        picker.connect("notify::rgba", picked)
        box.append(picker)
        box.append(entry)
        for value, name in prefs.NAMES.items():
            b = button("●", name + " · " + value, lambda v=value: entry.set_text(v))
            b.get_child().set_markup(f'<span foreground="{value}" size="large">●</span>')
            box.append(b)
        alpha = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 5, 100, 1)
        alpha.set_size_request(110, -1)
        alpha.set_draw_value(True)
        alpha.set_value_pos(Gtk.PositionType.RIGHT)
        alpha.set_value(
            100 * (self.selected[2].opacity if self.selected else self.style["opacity"])
        )
        alpha.set_tooltip_text("Opacity (%)")
        box.append(alpha)

        def apply():
            color = entry.get_text().lower()
            if not prefs.valid(color):
                self.notify("Enter a color such as #FFCC00.")
                return False
            if index is not None:
                pins = self.style["pins"].copy()
                if color in pins and (index == "add" or pins.index(color) != index):
                    self.notify("This color is already pinned.")
                    return False
                if index == "add":
                    pins.append(color)
                else:
                    pins[index] = color
                self.configure(self.kind, pins=pins)
            self.set_color(color, opacity=alpha.get_value() / 100)

        self.input(box, entry, apply)
