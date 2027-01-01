"""Transient GTK markup window for a single Zathura instance."""

import math
import os
import re
from pathlib import Path

import cairo
import gi
import pikepdf

from . import model, render
from .pdf_document import Document, Mark, selection

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

TOOLS = {
    "h": "Highlight",
    "p": "Ink",
    "e": "Erase",
    "t": "FreeText",
    "u": "Underline",
    "s": "StrikeOut",
}
CONTROL = Gdk.ModifierType.CONTROL_MASK
ERRORS = (
    OSError,
    ValueError,
    RuntimeError,
    GLib.Error,
    pikepdf.PdfError,
    pikepdf.PasswordError,
    cairo.Error,
)


def reader(name):
    model.require(
        re.fullmatch(r"org\.pwmt\.zathura\.PID-\d+", name),
        "Launch annotation mode with F8 in Zathura.",
    )
    proxy = Gio.DBusProxy.new_for_bus_sync(
        Gio.BusType.SESSION,
        Gio.DBusProxyFlags.DO_NOT_AUTO_START,
        None,
        name,
        "/org/pwmt/zathura",
        "org.pwmt.zathura",
        None,
    )
    model.require(proxy.get_name_owner(), "Reader unavailable")
    return proxy


def current(proxy):
    def get(key):
        value = proxy.get_cached_property(key)
        model.require(value is not None, "Open a local PDF first.")
        return value.unpack()

    path = Path(get("filename"))
    model.require(path.is_absolute() and path.is_file(), "Open a local PDF first.")
    return path.resolve(), get("pagenumber")


def alert(parent, message):
    dialog = Gtk.MessageDialog(
        transient_for=parent,
        modal=True,
        message_type=Gtk.MessageType.WARNING,
        buttons=Gtk.ButtonsType.CLOSE,
        text=str(message),
    )
    dialog.run()
    dialog.destroy()


class Editor(Gtk.Window):
    def __init__(self, doc, index, proxy):
        super().__init__()
        self.doc, self.index, self.proxy = doc, index, proxy
        self.source = doc.path
        self.owner = proxy.get_name_owner()
        # A dialog floats over the reader in dwm without retile or zoom changes.
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        bounds = self.get_display().get_monitor_at_point(0, 0).get_workarea()
        self.set_default_size(min(1000, bounds.width - 32), min(760, bounds.height - 48))
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_name("pdf")
        self.set_icon_name("org.pwmt.zathura")
        self.connect("delete-event", lambda *_: not self.leave())
        self.connect("destroy", lambda *_: Gtk.main_quit())
        self.connect("key-press-event", self.key)
        self.tool = "Highlight"
        self.drag = []
        self.scale = 1
        self.layer = None
        c = model.load()
        self.width = c["pen_width"]
        self.colors = {"Highlight": c["highlight_color"], "Ink": c["pen_color"]}
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.theme()
        # The settings store replaces the file atomically during Apply.
        self.monitor = Gio.File.new_for_path(str(model.CONFIG)).monitor_directory(
            Gio.FileMonitorFlags.NONE, None
        )
        self.monitor.connect("changed", self.config_changed)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(box)
        self.toolbar = Gtk.Box(spacing=3, border_width=5)
        self.toolbar.set_name("tools")
        strip = Gtk.ScrolledWindow()
        strip.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        strip.add(self.toolbar)
        box.pack_start(strip, False, False, 0)
        self.strip = strip

        def button(title, tip, callback):
            b = Gtk.Button.new_with_label(title)
            b.set_tooltip_text(tip)
            b.set_can_focus(False)
            b.connect("clicked", lambda *_: callback())
            self.toolbar.pack_start(b, False, False, 0)
            return b

        self.buttons = {}
        for key, title in zip(TOOLS, ("Highlight", "Pen", "Erase", "Note", "Underline", "Strike")):
            self.buttons[key] = button(
                title, f"{title} ({key.upper()})", lambda k=key: self.choose(k)
            )
        self.swatch = button("●", "Choose color (C)", self.color_dialog)
        button("−", "Thinner pen ([)", lambda: self.thickness(-1))
        self.size = Gtk.Label()
        self.toolbar.pack_start(self.size, False, False, 3)
        button("+", "Thicker pen (])", lambda: self.thickness(1))
        self.back = button("↶", "Undo (Ctrl+Z)", lambda: self.history(False))
        self.forward = button("↷", "Redo (Ctrl+Shift+Z)", lambda: self.history(True))
        self.toolbar.pack_start(Gtk.Box(), True, True, 0)
        button("Save", "Save (Ctrl+S)", self.save)
        button("Save as", "Save As (Ctrl+Shift+S)", lambda: self.save(True))
        button("Done", "Return to reader (F8)", self.close)
        button("⌃", "Toggle toolbar (Tab)", self.toggle)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_kinetic_scrolling(False)
        box.pack_start(self.scroll, True, True, 0)
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_halign(Gtk.Align.CENTER)
        self.canvas.set_valign(Gtk.Align.START)
        self.scroll.add(self.canvas)
        self.canvas.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.SCROLL_MASK
        )
        self.canvas.connect("draw", self.draw)
        self.canvas.connect("notify::scale-factor", lambda *_: self.zoom(self.scale))
        self.canvas.connect("button-press-event", self.press)
        self.canvas.connect("motion-notify-event", self.motion)
        self.canvas.connect("button-release-event", self.release)
        self.canvas.connect("scroll-event", self.wheel)
        self.status = Gtk.Label()
        self.status.set_margin_top(4)
        self.status.set_margin_bottom(4)
        box.pack_end(self.status, False, False, 0)
        self.show_all()
        strip.set_visible(c["pdf_toolbar"])
        self.load_page(index)
        self.choose("h")
        GLib.idle_add(self.fit, c["pdf_zoom"] == "Fit page")

    def config_changed(self, monitor, file, other, event):
        if file.get_basename() == model.FILE.name or (
            other and other.get_basename() == model.FILE.name
        ):
            self.theme()
            self.update()

    def theme(self):
        c = model.load()
        p = self.palette = render.palette(c)
        self.css.load_from_data(
            f"""
        #pdf, #pdf viewport {{ background: {p["background"]}; color: {p["muted"]};
          font: {c["font_size"]}pt "{c["mono"]}", "{c["arabic_font"]}", monospace; }}
        #tools {{background: {p["surface"]};}}
        #tools button {{color: {p["text"]}; background: {p["surface"]}; border: none;
          box-shadow: none; text-shadow: none; border-radius: 5px; padding: 4px 8px;
          min-height: 22px; min-width: 14px; }}
        #tools button:hover {{background: {p["hover"]};}}
        #tools button.active {{background: {p["primary"]}; color: {p["on_accent"]};}}
        #tools button:disabled {{color: {p["disabled"]};}}
        """.encode()
        )

    def load_page(self, index):
        if 0 <= index < len(self.doc.pdf.pages):
            self.index = index
            self.drag = []
            self.page = self.doc.base_page(index)
            self.zoom(self.scale)
            self.scroll.get_vadjustment().set_value(0)
            self.update()

    def fit(self, page=False):
        w, h = self.page.get_size()
        width = (self.scroll.get_allocated_width() - 22) / w
        self.zoom(min(width, (self.scroll.get_allocated_height() - 8) / h) if page else width)

    def zoom(self, scale):
        w, h = self.page.get_size()
        self.scale = max(0.05, min(6, scale, 32000 / max(w, h)))
        self.layer = None
        self.drag = []
        self.canvas.set_size_request(math.ceil(w * self.scale), math.ceil(h * self.scale))
        self.canvas.queue_draw()
        self.update()

    def wheel(self, widget, event):
        if event.state & CONTROL:
            self.zoom(
                self.scale * (1.15 if event.direction == Gdk.ScrollDirection.UP else 1 / 1.15)
            )
            return True
        return False

    def draw(self, canvas, ctx):
        w, h = self.page.get_size()
        ctx.scale(self.scale, self.scale)
        ctx.set_source_rgb(1, 1, 1)
        ctx.paint()
        factor = self.scale * canvas.get_scale_factor()
        # One bounded surface. Above the limit render through GTK's damage clip.
        if w * h * factor * factor <= 8_000_000:
            if self.layer is None:
                self.layer = cairo.ImageSurface(
                    cairo.FORMAT_RGB24, math.ceil(w * factor), math.ceil(h * factor)
                )
                self.layer.set_device_scale(factor, factor)
                base = cairo.Context(self.layer)
                base.set_source_rgb(1, 1, 1)
                base.paint()
                self.page.render(base)
            ctx.set_source_surface(self.layer)
            ctx.paint()
        else:
            self.page.render(ctx)
        for mark in self.doc.marks.get(self.index, ()):
            mark.draw(ctx)
        if len(self.drag) > 1 and (mark := self.pending()):
            mark.draw(ctx)

    def point(self, event):
        w, h = self.page.get_size()
        return max(0, min(w, event.x / self.scale)), max(0, min(h, event.y / self.scale))

    def color_key(self):
        return "Highlight" if self.tool == "Highlight" else "Ink"

    def color(self):
        key = self.color_key()
        return self.colors[key] or self.palette["warning" if key == "Highlight" else "primary"]

    def pending(self):
        if self.tool == "Ink":
            return Mark.ink(self.color(), self.width, self.drag)
        rects = selection(self.page, self.drag[0], self.drag[-1], self.tool)
        if rects:
            return Mark(self.tool, self.color(), 1.5, tuple(rects))

    def press(self, canvas, event):
        if event.button != 1 or event.type != Gdk.EventType.BUTTON_PRESS or not self.tool:
            return False
        x, y = self.point(event)
        source = event.get_source_device()
        if self.tool == "Erase" or (source and source.get_source() == Gdk.InputSource.ERASER):
            if self.doc.erase(self.index, x, y):
                self.refresh()
        elif self.tool == "FreeText":
            self.note(x, y)
        else:
            self.drag = [(x, y)]
        return True

    def motion(self, canvas, event):
        if self.drag:
            if self.tool != "Ink":
                self.drag = self.drag[:1]
            self.drag.append(self.point(event))
            canvas.queue_draw()
        return True

    def release(self, canvas, event):
        if event.button == 1 and self.drag:
            self.drag.append(self.point(event))
            mark = self.pending()
            if mark:
                self.doc.change(self.index, mark)
            self.drag = []
            self.update()
        return True

    def note(self, x, y):
        dialog = Gtk.Dialog(title="Text note", transient_for=self, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Add note", Gtk.ResponseType.OK)
        entry = Gtk.Entry(width_chars=38, max_length=160, activates_default=True)
        dialog.get_content_area().set_border_width(12)
        dialog.get_content_area().add(entry)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        ok = dialog.run() == Gtk.ResponseType.OK
        text = entry.get_text().strip()
        dialog.destroy()
        if ok and text:
            w, h = self.page.get_size()
            width = min(w, 270)
            height = min(h, 12 + 20 * math.ceil(len(text) / 22))
            x, y = min(x, w - width), min(y, h - height)
            self.doc.change(
                self.index,
                Mark("FreeText", self.color(), 1, ((x, y, x + width, y + height),), text=text),
            )
            self.update()

    def color_dialog(self):
        dlg = Gtk.ColorChooserDialog(title="Annotation color", transient_for=self)
        dlg.set_use_alpha(False)
        color = Gdk.RGBA()
        color.parse(self.color())
        dlg.set_rgba(color)
        if dlg.run() == Gtk.ResponseType.OK:
            c = dlg.get_rgba()
            self.colors[self.color_key()] = (
                "#" + bytes(round(v * 255) for v in (c.red, c.green, c.blue)).hex()
            )
        dlg.destroy()
        self.update()

    def thickness(self, delta):
        self.width = max(1, min(32, self.width + delta))
        self.update()

    def toggle(self):
        self.strip.set_visible(not self.strip.get_visible())

    def choose(self, key):
        self.drag = []
        self.tool = TOOLS.get(key)
        for k, b in self.buttons.items():
            style = b.get_style_context()
            (style.add_class if k == key else style.remove_class)("active")
        self.update()

    def update(self):
        self.size.set_text(str(self.width))
        self.swatch.get_child().set_markup(f'<span foreground="{self.color()}">●</span>')
        self.back.set_sensitive(bool(self.doc.undo))
        self.forward.set_sensitive(bool(self.doc.redo))
        self.set_title(("• " if self.doc.dirty else "") + self.doc.path.name + " — Annotate")
        self.status.set_text(
            f"{self.index + 1} / {len(self.doc.pdf.pages)}    {self.scale:.0%}    "
            f"{self.tool or 'View'}    PgUp / PgDn   ·   Tab tools   ·   F8 return"
        )
        self.canvas.queue_draw()

    def refresh(self):
        self.page = self.doc.base_page(self.index)
        self.layer = None
        self.update()

    def history(self, redo):
        index = self.doc.history(redo)
        if index is not None:
            if index != self.index:
                self.load_page(index)
            else:
                self.refresh()

    def save(self, as_new=False):
        path = self.doc.path
        if (
            as_new
            or not os.access(path, os.W_OK)
            or not os.access(path.parent, os.W_OK)
            or not path.stat().st_mode & 0o222
        ):
            dlg = Gtk.FileChooserDialog(
                title="Save annotated PDF", transient_for=self, action=Gtk.FileChooserAction.SAVE
            )
            dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
            dlg.set_do_overwrite_confirmation(True)
            dlg.set_current_folder(str(path.parent))
            dlg.set_current_name(path.stem + "-annotated.pdf")
            ok = dlg.run() == Gtk.ResponseType.OK
            target = dlg.get_filename()
            dlg.destroy()
            if not ok or not target:
                return False
            path = Path(target)
        try:
            self.doc.save(path)
        except ERRORS as e:
            alert(self, "Save failed. Your edits are still open.\n" + str(e))
            return False
        self.update()
        self.status.set_text("Saved   ·   " + self.doc.path.name)
        return True

    def leave(self):
        if self.doc.dirty:
            dialog = Gtk.MessageDialog(
                transient_for=self, modal=True, text="Save changes before returning?"
            )
            dialog.set_title("Unsaved annotations")
            dialog.add_buttons(
                "Discard",
                Gtk.ResponseType.REJECT,
                "Cancel",
                Gtk.ResponseType.CANCEL,
                "Save",
                Gtk.ResponseType.ACCEPT,
            )
            dialog.set_default_response(Gtk.ResponseType.CANCEL)
            response = dialog.run()
            dialog.destroy()
            if response != Gtk.ResponseType.REJECT and not (
                response == Gtk.ResponseType.ACCEPT and self.save()
            ):
                return False
        # The GLib file monitor refreshes in-place saves. Follow Save As only if
        # this exact bus owner is still displaying the original document.
        try:
            if (
                self.doc.path != self.source
                and self.proxy.get_name_owner() == self.owner
                and current(reader(self.proxy.get_name()))[0] == self.source
            ):
                self.proxy.call_sync(
                    "OpenDocument",
                    GLib.Variant("(ssi)", (str(self.doc.path), "", self.index)),
                    Gio.DBusCallFlags.NO_AUTO_START,
                    2000,
                    None,
                )
        except ERRORS:
            pass
        return True

    def key(self, window, event):
        name = Gdk.keyval_name(event.keyval) or ""
        key = name.lower()
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        if event.state & CONTROL:
            if key == "s":
                self.save(shift)
            elif key == "z":
                self.history(shift)
            else:
                return False
        elif key in TOOLS:
            self.choose(key)
        elif key == "c":
            self.color_dialog()
        elif key == "tab":
            self.toggle()
        elif key in ("bracketleft", "bracketright"):
            self.thickness(1 if key == "bracketright" else -1)
        elif key == "escape" and self.drag:
            self.drag = []
            self.update()
        elif key == "escape" and self.tool:
            self.choose(None)
        elif key in ("f8", "escape"):
            self.close()
        elif key in ("page_up", "page_down"):
            self.load_page(self.index + (1 if key == "page_down" else -1))
        elif key in ("plus", "equal", "minus"):
            self.zoom(self.scale * (1 / 1.15 if key == "minus" else 1.15))
        elif key == "0":
            self.fit()
        else:
            return False
        return True


def main(name=""):
    try:
        proxy = reader(name)
        path, index = current(proxy)
        doc = Document(path)
        try:
            window = Editor(doc, index, proxy)
            window.present()
            Gtk.main()
        finally:
            doc.close()
    except ERRORS as e:
        alert(None, str(e))
        return 1
    return 0
