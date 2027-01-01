"""In-process GTK 4 controls and page interaction for the patched reader."""

import math
import os
import tempfile
from dataclasses import replace

import _zdwm as native
import gi

from . import model, render
from .pdf_document import Document, Mark, identity, selection
from .pdf_eraser import Eraser
from .pdf_recovery import Journal, restore
from .pdf_toolbar import BrushControls, button

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

TOOLS = {
    "v": ("Select", "Select"),
    "h": ("Highlight", "Highlight"),
    "p": ("Ink", "Pen"),
    "e": ("Erase", "Erase"),
    "t": ("FreeText", "Note"),
    "u": ("Underline", "Underline"),
    "s": ("StrikeOut", "Strike"),
}


class Session(BrushControls):
    def __init__(self, window, view, path):
        self.doc = Document(path)
        self.journal = Journal(self.doc.path)
        self.window, self.view = window, view
        self.overlay = window.get_child()
        self.active = self.modal = self.space = False
        self.drag = self.pan = self.selected = self.inline = None
        self.delayed = self.timeout = self.deadline = 0
        self.commit_note = None
        self.filtered = {}
        self.sizes = {}
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            window.get_display(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_USER
        )
        c = model.load()
        self.eraser = None
        self.freehand = False
        self.visible = c["pdf_toolbar"]
        self.theme()
        self.monitor = Gio.File.new_for_path(str(model.CONFIG)).monitor_directory(
            Gio.FileMonitorFlags.NONE, None
        )
        self.monitor_id = self.monitor.connect("changed", self.config_changed)
        self.bar = Gtk.Box(spacing=2, name="marks")
        self.strip = self.panel(self.bar, 12)
        self.buttons = {}
        for k, (kind, label) in TOOLS.items():
            b = button(label, f"{label} ({k.upper()})", lambda name=kind: self.choose(name))
            self.buttons[kind] = b
            self.bar.append(b)
        self.setup_brushes(c)
        self.minus = button("−", "Thinner ([)", lambda: self.thickness(-1))
        self.plus = button("+", "Thicker (])", lambda: self.thickness(1))
        self.size = Gtk.Label()
        self.back = button("↶", "Undo (Ctrl+Z)", lambda: self.history(False))
        self.forward = button("↷", "Redo (Ctrl+Shift+Z)", lambda: self.history(True))
        for widget in (
            self.port,
            self.add_pin,
            self.mode,
            self.minus,
            self.size,
            self.plus,
            self.back,
            self.forward,
            button("Save", "Save (Ctrl+S)", self.save),
            button("Save as", "Save As (Ctrl+Shift+S)", lambda: self.save(True)),
            button("Done", "Return to reading (F8)", self.toggle),
        ):
            self.bar.append(widget)
        self.toast = Gtk.Label(
            name="mark-toast",
            visible=False,
            can_target=False,
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.END,
            margin_bottom=42,
            wrap=True,
            max_width_chars=64,
        )
        self.overlay.add_overlay(self.toast)
        self.resize_id = view.get_hadjustment().connect("changed", self.resize)
        self.compact = None
        self.resize(view.get_hadjustment())
        self.update()

    def resize(self, adjustment):
        width = adjustment.get_page_size()
        compact = width < 892
        self.port.set_max_content_width(max(82, int(width) - (447 if compact else 798)))
        if compact != self.compact:
            self.compact = compact
            for key, (kind, label) in TOOLS.items():
                self.buttons[kind].set_label(key.upper() if compact else label)
            (self.strip.add_css_class if compact else self.strip.remove_css_class)("compact")

    def panel(self, box, margin):
        strip = Gtk.ScrolledWindow(
            halign=Gtk.Align.CENTER,
            valign=Gtk.Align.START,
            margin_top=margin,
            propagate_natural_width=True,
            propagate_natural_height=True,
        )
        strip.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        strip.set_child(box)
        self.overlay.add_overlay(strip)
        strip.add_css_class("mark-panel")
        return strip

    def config_changed(self, _monitor, file, other, _event):
        if any(f and f.get_basename() == model.FILE.name for f in (file, other)):
            self.theme()

    def theme(self):
        c = model.load()
        p = render.palette(c)
        light = sum(render.rgb(p["surface"])) > sum(render.rgb(p["text"]))
        self.css.load_from_string(f"""
        .mark-panel, #mark-dialog, #mark-toast {{
          background: {p["surface"]}; color: {p["text"]}; border: 1px solid {p["border"]};
          border-radius: 9px; padding: 5px; font: {c["font_size"]}pt "{c["mono"]}", "{c["arabic_font"]}", monospace;
        }}
        .mark-panel label, #mark-dialog label {{ color: {p["text"]}; }}
        .mark-panel button, #mark-dialog button {{
          color: {p["text"]}; background: {p["surface"]}; border: none;
          box-shadow: none; text-shadow: none; border-radius: 5px; padding: 4px 7px;
          min-height: 22px; min-width: 14px; transition: background-color 100ms ease;
        }}
        .mark-panel.compact button {{padding:4px;min-width:12px;}}
        .mark-panel button.add-pin {{border: 1px solid {p["muted"]};border-radius: 50%;padding: 0; min-width: 22px; min-height:22px; margin:4px;}}
        .mark-panel drawingarea {{color:{p["text"]};}}
        .brush-menu contents {{background:{p["surface"]};padding: 2px;}}
        .mark-panel entry text, .mark-panel scale value {{color:{p["text"]};}}
        .mark-panel entry text selection {{background:{p["primary"]};color:{p["on_accent"]};}}
        .mark-panel button:hover, #mark-dialog button:hover {{background: {p["hover"]};}}
        .mark-panel button.active, .mark-panel button.active > label, #mark-dialog button.active, #mark-dialog button.active label
          {{background: {p["primary"]}; color: {p["on_accent"]};}}
        .mark-panel button:disabled label {{color: {p["disabled"]};}}
        .mark-panel entry {{ background: {p["elevated"]}; color: {p["text"]}; border-color: {p["focus"]}; }}
        .mark-panel scale highlight {{ background: {p["primary"]}; }}
        #mark-toast {{ padding: 7px 14px; color: {p["secondary"]}; }}
        #mark-dialog {{padding: 18px;}}
        #mark-dialog .title {{font-weight: bold;}}
        #mark-dialog.save-confirm button {{
          background: {p["text"] if light else p["elevated"]};
          color: {p["surface"] if light else p["text"]};
          border: 1px solid {p["muted"] if light else p["border"]};
          min-width: 60px; padding: 5px 10px; transition: none;
          outline: 2px solid transparent; outline-offset: 2px;
        }}
        #mark-dialog.save-confirm button label {{color: inherit;}}
        #mark-dialog.save-confirm button:hover:not(:focus) {{
          background: {p["shadow"] if light else p["hover"]}; border-color: {p["muted"]};
        }}
        #mark-dialog.save-confirm button:focus {{
          color: {p["background"]}; border-color: transparent; outline-color: {p["text"]};
        }}
        #mark-dialog.save-confirm button.save:focus {{background: {p["ansi"][2]};}}
        #mark-dialog.save-confirm button.discard:focus {{background: {p["error"]};}}
        #mark-dialog.save-confirm button.cancel:focus {{background: {p["secondary"]};}}
        """)

    def notify(self, text):
        self.toast.set_text(str(text))
        self.toast.set_visible(True)
        if self.timeout:
            GLib.source_remove(self.timeout)

        def hide():
            self.toast.set_visible(False)
            self.timeout = 0
            return False

        self.timeout = GLib.timeout_add(2800, hide)

    def ask(self, title, message, choices, *, save_prompt=False):
        loop = GLib.MainLoop()
        result = None
        dialog = Gtk.Window(title=title, transient_for=self.window, modal=True, resizable=False)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, name="mark-dialog")
        if save_prompt:
            body.add_css_class("save-confirm")
        dialog.set_child(body)
        heading = Gtk.Label(label=title, xalign=0, wrap=True, max_width_chars=48)
        heading.add_css_class("title")
        body.append(heading)
        body.append(Gtk.Label(label=message, xalign=0, wrap=True, max_width_chars=48))
        row = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        body.append(row)

        def finish(value=None):
            nonlocal result
            result = value
            loop.quit()
            return True

        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda _, k, *args: k == Gdk.KEY_Escape and finish())
        dialog.add_controller(keys)
        dialog.connect("close-request", lambda *_: finish())
        for i, value in enumerate(choices):
            b = button(value, value, lambda v=value: finish(v))
            b.set_focusable(True)
            if save_prompt:
                b.add_css_class(value.lower())
            elif not i:
                b.add_css_class("active")
            row.append(b)
        dialog.set_focus(row.get_first_child() if save_prompt else row.get_last_child())
        self.modal = True
        try:
            dialog.present()
            loop.run()
        finally:
            dialog.destroy()
            self.modal = False
        return result

    def recover(self):
        try:
            for candidate, data in self.journal.candidates():
                if tuple(data["version"]) != self.doc.version:
                    self.notify("Recovery kept separately. This PDF has changed.")
                    continue
                choice = self.ask(
                    "Restore pending annotations?",
                    self.doc.path.name,
                    ("Restore", "Discard", "Later"),
                )
                if choice == "Discard":
                    candidate.clear()
                if choice == "Restore":
                    restore(self.doc, data)
                    options = data["options"]
                    if options.get("tool") in self.buttons:
                        self.tool = options["tool"]
                    # Accept journals created by the previous reader too.
                    for kind, color in options.get("colors", {}).items():
                        if kind in self.prefs.values and "color" in self.prefs.values[kind]:
                            style = self.prefs.values[kind]
                            style["color"] = color
                            style["opacity"] = options["opacity"][kind]
                            style["width"] = options.get("widths", {}).get(
                                kind, options.get("width", style["width"])
                            )
                    for n in data["pages"]:
                        self.refresh(int(n))
                    self.update()
                    self.persist()
                    if self.journal.path.exists():
                        candidate.clear()
                    break
        except Exception as e:
            self.notify(f"Recovery retained. {e}")

    def stop_writes(self):
        for token in (self.delayed, self.deadline):
            if token:
                GLib.source_remove(token)
        self.delayed = self.deadline = 0

    def persist(self):
        self.stop_writes()
        try:
            self.journal.write(
                self.doc,
                dict(
                    tool=self.tool,
                    colors={k: v["color"] for k, v in self.prefs.values.items() if "color" in v},
                    widths={k: v["width"] for k, v in self.prefs.values.items() if "color" in v},
                    opacity={k: v["opacity"] for k, v in self.prefs.values.items() if "color" in v},
                ),
            )
        except Exception as e:
            self.notify(f"Recovery write failed. Save manually. {e}")
        return False

    def update(self, path=None):
        for kind, b in self.buttons.items():
            (b.add_css_class if kind == self.tool else b.remove_css_class)("active")
        self.brush_controls()
        self.back.set_sensitive(bool(self.doc.undo))
        self.forward.set_sensitive(bool(self.doc.redo))
        self.strip.set_visible(self.active and self.visible)
        native.status(self.doc.dirty, self.active, path)

    def refresh(self, n):
        removed = {i for page, i in self.doc.removed if page == n}
        # On the first hit to embedded ink, lift the page's editable
        # vectors into the preview together. This keeps the backend out
        # of the motion loop. Return untouched appearances on release.
        if self.eraser and self.eraser.hidden.get(n):
            removed.update(self.eraser.imported[n])
        if removed == self.filtered.get(n, set()):
            native.redraw(n)
        elif removed:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "page.pdf")
                with open(path, "wb") as stream:
                    self.doc.filtered(n, stream, removed)
                native.redraw(n, path)
        else:
            native.redraw(n, "")
        self.filtered[n] = removed

    def changed(self, *pages):
        if self.delayed:
            GLib.source_remove(self.delayed)
            self.delayed = 0
        if self.doc.dirty:
            self.delayed = GLib.timeout_add(350, self.persist)
            if not self.deadline:
                self.deadline = GLib.timeout_add(2000, self.persist)
        else:
            self.stop_writes()
            self.journal.clear()
        self.update()
        for n in pages:
            self.refresh(n)

    def select(self, item=None):
        old, self.selected = self.selected, item
        for current in (old, item):
            if current:
                native.redraw(current[0])

    def cancel(self):
        self.end_erase()
        if self.inline:
            self.overlay.remove_overlay(self.inline)
            self.inline = None
            self.commit_note = None
            self.view.get_parent().grab_focus()
        self.pan = None
        if self.drag:
            n = self.drag[0]
            self.drag = None
            native.redraw(n)
        self.select()

    def toggle(self):
        if self.commit_note:
            self.commit_note()
        self.cancel()
        self.space = False
        self.active = not self.active
        self.update()

    def choose(self, kind):
        if self.commit_note:
            self.commit_note()
        self.cancel()
        self.tool = kind
        self.configure("session", tool=kind)
        self.update()

    def history(self, redo):
        self.cancel()
        pages = self.doc.history(redo)
        if pages:
            self.changed(*pages)

    def edit(self, **properties):
        if self.selected:
            n, ref, mark = self.selected
            if isinstance(ref, int) and len(self.doc.embedded(n, ref)) > 1:
                self.notify("Use the eraser to edit grouped strokes.")
                return
            if mark.kind == "Ink" and "width" in properties:
                new = Mark.ink(
                    mark.color, properties["width"], mark.points, mark.opacity, mark.pressure
                )
            else:
                new = replace(mark, **properties)
            if new != mark:
                self.doc.replace(n, ref, new)
                self.selected = (n, new, new)
                self.changed(n)

    def thickness(self, delta):
        if not self.style:
            return
        if self.tool == "Erase":
            value = max(2, min(120, self.width + 2 * delta))
        else:
            value = max(1, min(64, round(self.width) + delta))
        if self.selected:
            self.edit(width=value)
        else:
            self.configure(self.kind, width=value)
        self.update()

    def input(self, box, entry, apply, *, note=False):
        if self.inline:
            self.overlay.remove_overlay(self.inline)

        def close(commit=False):
            if commit and apply() is False:
                return
            self.overlay.remove_overlay(self.inline)
            self.inline = None
            self.commit_note = None
            self.view.get_parent().grab_focus()

        box.append(button("Apply", "Apply (Enter)", lambda: close(True)))
        box.append(button("×", "Cancel (Esc)", close))
        entry.connect("activate", lambda *_: close(True))
        keys = Gtk.EventControllerKey()

        def pressed(_, k, *args):
            if k == Gdk.KEY_F8:
                self.toggle()
                return True
            if k == Gdk.KEY_Escape:
                close()
                return True
            return False

        keys.connect("key-pressed", pressed)
        box.add_controller(keys)
        self.inline = self.panel(box, 68 if self.visible else 12)
        self.commit_note = (lambda: close(bool(entry.get_text().strip()))) if note else None
        entry.grab_focus()

    def note(self, n, x, y, existing=False):
        box = Gtk.Box(spacing=5)
        entry = Gtk.Entry(placeholder_text="Write a note", width_chars=35, max_length=160)
        if existing:
            entry.set_text(self.selected[2].text)
        box.append(entry)

        def apply():
            text = entry.get_text().strip()
            if not text:
                return False
            if existing:
                self.edit(text=text)
            else:
                w, h = self.size_of(n)
                left = max(0, min(x, w - 240))
                top = max(0, min(y, h - 88))
                rect = (left, top, min(w, left + 240), min(h, top + 88))
                self.doc.change(
                    n,
                    Mark(
                        "FreeText",
                        self.style["color"],
                        self.width,
                        (rect,),
                        text=text,
                        opacity=self.style["opacity"],
                    ),
                )
                self.changed(n)

        self.input(box, entry, apply, note=True)

    def size_of(self, n):
        if n not in self.sizes:
            self.sizes[n] = self.doc.view.get_page(n).get_size()
        return self.sizes[n]

    def preview(self):
        n, points, pressures = self.drag
        kind = self.tool
        color = self.style["color"]
        opacity = self.style["opacity"]
        if self.freehand:
            return Mark.ink(color, self.width, points, opacity, pressures)
        areas = selection(self.doc.view.get_page(n), points[0], points[-1], kind)
        if areas:
            return Mark(kind, color, self.width, tuple(areas), opacity=opacity)

    def draw(self, n, ctx, w, h):
        preview = self.eraser and self.eraser.hidden.get(n)
        if (
            not preview
            and not self.doc.marks.get(n)
            and not (self.drag and self.drag[0] == n or self.selected and self.selected[0] == n)
        ):
            return
        width, height = self.size_of(n)
        ctx.scale(w / width, h / height)
        if preview:
            for i, group in self.eraser.imported[n].items():
                if (n, i) not in self.doc.removed:
                    for mark in group:
                        mark.draw(ctx)
        for mark in self.doc.marks.get(n, ()):
            mark.draw(ctx)
        if self.drag and self.drag[0] == n and len(self.drag[1]) > 1:
            mark = self.preview()
            if mark:
                mark.draw(ctx)
        if self.selected and self.selected[0] == n:
            ctx.set_source_rgb(0.1, 0.5, 0.9)
            ctx.set_line_width(1)
            ctx.set_dash([3, 2])
            for x, y, r, b in self.selected[2].rects:
                ctx.rectangle(x - 2, y - 2, r - x + 4, b - y + 4)
            ctx.stroke()

    def finish(self):
        n, points, _ = self.drag
        mark = self.preview() if len(points) > 1 else None
        self.drag = None
        if mark:
            self.doc.change(n, mark)
            self.changed(n)
        else:
            native.redraw(n)

    def end_erase(self, cancel=False):
        if self.eraser:
            gesture, self.eraser = self.eraser, None
            pages = gesture.finish(cancel)
            if pages:
                self.changed(*pages)

    def erase_pointer(self, action, n, x, y, u, v, w, h, scale):
        self.move_cursor(x, y)
        if action == "press":
            self.cancel()
            self.eraser = Eraser(self.doc, self.style["mode"] == "Object")
        if self.eraser:
            if n < 0 or min(w, h, scale) <= 0:
                self.eraser.previous = None
            else:
                width, height = self.size_of(n)
                point = (u * width / w, v * height / h)
                radius = self.width * width / (2 * scale * w)
                filtered = bool(self.eraser.hidden.get(n))
                if self.eraser.sweep(n, point, radius):
                    if not filtered and self.eraser.hidden[n]:
                        self.refresh(n)
                    else:
                        native.redraw(n)
            if action == "release":
                self.end_erase()
        return True

    def pointer(self, action, button, n, x, y, u, v, w, h, pressure, scale, shift):
        if self.modal or self.inline:
            return True
        if action == "press" and (button == 2 or self.space):
            self.end_erase()
            self.cursor_layer.hide()
            self.pan = (x, y)
            return True
        if self.pan:
            for coord, prev, adj in zip(
                (x, y), self.pan, (self.view.get_hadjustment(), self.view.get_vadjustment())
            ):
                adj.set_value(adj.get_value() + prev - coord)
            self.pan = None if action == "release" else (x, y)
            return True
        if self.tool == "Erase" and not self.space:
            return self.erase_pointer(action, n, x, y, u, v, w, h, scale)
        if self.drag and n != self.drag[0]:
            self.finish()
        if n < 0 or w <= 0 or h <= 0 or action != "press" and not self.drag:
            return action == "release"
        width, height = self.size_of(n)
        point = (max(0, min(width, u * width / w)), max(0, min(height, v * height / h)))
        force = 0.25 + 0.75 * min(1, pressure) if pressure >= 0 else 1
        if action == "press":
            self.cancel()
            if self.tool in ("Select", "FreeText"):
                found = self.doc.find(n, *point)
                if self.tool == "Select":
                    self.select((n, *found) if found else None)
                    self.update()
                elif self.tool == "FreeText":
                    existing = found and found[1].kind == "FreeText"
                    if existing:
                        self.select((n, *found))
                    self.note(n, *point, existing)
            else:
                self.freehand = self.tool == "Ink" or (self.tool == "Highlight" and shift)
                self.drag = (n, [point], [force] if pressure >= 0 else [])
        elif self.drag:
            _, points, pressures = self.drag
            if math.dist(points[-1], point) > 0.35:
                if self.freehand and len(points) > 1 and action != "release":
                    # A short three-sample filter reduces jitter without moving endpoints.
                    points[-1] = tuple(
                        (a + 6 * b + c) / 8 for a, b, c in zip(points[-2], points[-1], point)
                    )
                points.append(point)
                if pressures:
                    pressures.append(force)
                native.redraw(n)
            if action == "release":
                self.finish()
        return True

    def release_space(self):
        self.space = False
        if self.active:
            self.refresh_cursor()

    def key(self, code, state):
        if self.modal or self.inline:
            return True
        mods = Gdk.ModifierType(state)
        name = Gdk.keyval_name(code) or ""
        key = name.lower()
        if mods & Gdk.ModifierType.CONTROL_MASK:
            shift = bool(mods & Gdk.ModifierType.SHIFT_MASK)
            if key == "s":
                self.save(shift)
            elif key == "z" and self.active:
                self.history(shift)
            else:
                return False
        elif mods & (Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        elif key == "f8":
            self.toggle()
        elif not self.active:
            return False
        elif key == "escape":
            if self.eraser:
                self.end_erase(cancel=True)
            elif self.drag or self.selected or self.pan:
                self.cancel()
                self.update()
            else:
                self.toggle()
        elif key in TOOLS:
            self.choose(TOOLS[key][0])
        elif len(key) == 1 and key in "123456789" and "pins" in self.style:
            self.select_pin(int(key) - 1)
        elif key == "c":
            self.palette()
        elif key == "space":
            self.end_erase()
            self.space = True
            self.refresh_cursor()
        elif key in ("bracketleft", "bracketright"):
            self.thickness(1 if key == "bracketright" else -1)
        elif key == "tab":
            self.visible = not self.visible
            self.update()
        elif key == "delete" and self.selected:
            n, ref, _ = self.selected
            self.select()
            self.doc.replace(n, ref, None)
            self.changed(n)
        elif key == "return" and self.selected and self.selected[2].kind == "FreeText":
            self.note(self.selected[0], 0, 0, True)
        else:
            return False
        return True

    def destination(self):
        dialog = Gtk.FileDialog(title="Save annotated PDF")
        dialog.set_initial_folder(Gio.File.new_for_path(str(self.doc.path.parent)))
        dialog.set_initial_name(self.doc.path.stem + "-annotated.pdf")
        loop = GLib.MainLoop()
        target = None

        def ready(dialog, result):
            nonlocal target
            try:
                target = dialog.save_finish(result).get_path()
            except GLib.Error:
                pass
            finally:
                loop.quit()

        self.modal = True
        try:
            dialog.save(self.window, None, ready)
            loop.run()
        finally:
            self.modal = False
        return target

    def save(self, copy=False):
        if self.modal:
            return False
        try:
            if self.commit_note:
                self.commit_note()
            if self.drag:
                self.finish()
            self.end_erase()
            path = self.doc.path
            if not copy and not self.doc.dirty:
                self.notify("No pending annotations")
                return True
            if not copy and path.exists() and identity(path) == self.doc.version:
                st = path.stat()
                copy = not (
                    st.st_uid == os.getuid()
                    and st.st_nlink == 1
                    and st.st_mode & 0o222
                    and os.access(path, os.W_OK)
                    and os.access(path.parent, os.W_OK)
                )
            target = self.destination() if copy else None
            if copy and not target:
                return False
            self.doc.save(target)
            self.stop_writes()
            self.update(str(self.doc.path))
            previous, self.journal = self.journal, Journal(self.doc.path)
            try:
                previous.clear()
            except OSError as e:
                previous.unlock()
                self.notify(f"Saved. Could not remove old recovery record. {e}")
                return True
            self.notify("Saved · " + self.doc.path.name)
            return True
        except Exception as e:
            self.notify(f"Save failed. {e}")
            return False

    def reload(self):
        if self.modal:
            return False
        try:
            changed = identity(self.doc.path) != self.doc.version
        except OSError:
            changed = True
        if changed and (self.doc.dirty or self.drag or self.eraser or self.commit_note):
            self.notify("PDF changed externally. Pending annotations kept. Use Save As.")
        return (
            changed
            and not self.doc.dirty
            and not self.drag
            and not self.eraser
            and not self.commit_note
        )

    def confirm(self):
        self.flush_preferences()
        if self.modal:
            return False
        if self.commit_note:
            self.commit_note()
        if self.drag:
            self.finish()
        self.end_erase()
        if not self.doc.dirty:
            return True
        answer = self.ask(
            f"Save changes to {self.doc.path.name}?",
            "Your annotations have not been saved.",
            ("Save", "Discard", "Cancel"),
            save_prompt=True,
        )
        if answer == "Discard":
            self.stop_writes()
            self.journal.clear()
            self.doc.saved = (self.doc.current(), self.doc.removed.copy())
            return True
        return answer == "Save" and self.save()

    def dispose(self):
        self.flush_preferences()
        self.active = False
        self.refresh_cursor()
        self.view.remove_controller(self.motion)
        self.overlay.remove_overlay(self.cursor_layer)
        self.stop_writes()
        if self.timeout:
            GLib.source_remove(self.timeout)
        self.view.get_hadjustment().disconnect(self.resize_id)
        self.monitor.disconnect(self.monitor_id)
        self.monitor.cancel()
        if self.doc.dirty:
            self.persist()
        self.journal.unlock()
        self.doc.close()
        self.port.get_hadjustment().disconnect_by_func(self.reveal_color)
        if self.reveal_timer:
            GLib.source_remove(self.reveal_timer)
        for widget in (self.strip, self.toast, self.inline):
            if widget:
                self.overlay.remove_overlay(widget)
        Gtk.StyleContext.remove_provider_for_display(self.window.get_display(), self.css)
        # GTK owns the clicked closures. Break their references to page data
        # and the reader when a document is replaced in the same process.
        self.__dict__.clear()
