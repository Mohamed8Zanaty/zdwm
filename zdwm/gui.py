"""zdwm Control Center. Widgets edit a draft. Only Apply publishes it."""

import copy
import os
import shutil
import subprocess as sp
import tomllib
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer
from PySide6.QtGui import QColor, QFont, QFontInfo, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QCompleter,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QSlider,
    QSpinBox,
    QWidget,
)

from . import VERSION, store, system, typography
from .model import COLORS, PAGES, ROOT, THEMES, defaults, load, validate
from .panels import Panels
from .render import palette
from .widgets import (
    PATHS,
    Diagram,
    Scene,
    Switch,
    Work,
    add,
    box,
    button,
    combo,
    icon,
    label,
    pixmap,
    style,
)

HELP = {
    "wallpaper": "Leave blank to follow the theme.",
    "accent": "Leave blank for the theme color.",
    "mode": "Choose light or dark surfaces, or follow the theme.",
    "bar_height": "Minimum in pixels. Grows to fit the font.",
    "smart_gaps": "Remove the outer gap for a single tiled window.",
    "padding": "Extra inset even with smart gaps enabled.",
    "pinned": "Workspace numbers to always show, for example 1 3.",
    "labels": "Nine short labels separated by spaces.",
    "clock": "strftime date and time, e.g. %a %d %b  %H:%M",
    "switch": "Alt + Shift by default. Super + Space also has a layout binding.",
    "keyboard": "US first keeps shortcuts working in Arabic.",
    "lock_minutes": "Zero disables idle locking. Suspend still uses xss-lock.",
    "display_sleep": "Minutes before DPMS sleeps. Zero disables the timer.",
    "tracker": "Start CourseTrack when ct is available.",
    "terminal_theme": "Choose Follow desktop for automatic palette updates.",
    "terminal_font": "Leave blank to use the desktop monospace font.",
    "extract_to": "Blank uses the current directory. Enter an absolute path.",
    "external_only": "Limit mount actions to removable media. Mounted locations stay visible.",
    "restore_tabs": "Reopen up to nine local folders on a launch without a path.",
    "file_sort": "Size sorting calculates folder sizes on demand.",
    "copy_on_select": "Also send mouse selections to the X clipboard.",
    "caps": "Remap Caps Lock for the current desktop.",
    "interval": "Seconds between status samples.",
    "blur": "Requires working GLX support in Picom.",
    "quiet": "Pause Dunst notifications until you turn this off.",
    "qt_theme": "Use the desktop palette in qt5ct and qt6ct.",
    "startup": "Commands are launched directly without shell expansion.",
}
DEPEND = {
    "numlock": "numlockx",
    "tracker": "ct",
    "touchpad": "xinput",
    "gtk_theme": "xsettingsd",
    "qt_theme": "qt5ct",
    "dpi": "xsettingsd",
    "dunst": "dunst",
    "pipewire": "pipewire",
    "copyq": "copyq",
    "picom": "picom",
}
for k in PAGES["Appearance"]["Effects"]:
    DEPEND[k] = "picom"
for group in PAGES["Notifications"].values():
    for k in group:
        DEPEND[k] = "dunst"


def pretty(k):
    return {
        "fastfetch": "Show Fastfetch on startup",
        "dpi": "Display DPI",
        "qt_theme": "Qt palette",
        "gtk_theme": "GTK theme",
        "mono": "Monospace font",
        "popup_font": "Popup font family",
        "popup_size": "Popup font size",
        "popup_weight": "Font weight",
        "master_percent": "Master width (%)",
        "delay": "Repeat delay (ms)",
        "repeat": "Repeat rate (keys/s)",
        "animation_ms": "Fade duration (ms)",
        "quiet": "Do not disturb",
        "tracker": "CourseTrack",
        "interval": "Refresh interval",
        "numlock": "Num Lock",
        "inactive_opacity": "Inactive opacity (%)",
        "lock_minutes": "Auto-lock (minutes)",
        "follow_mouse": "Focus follows mouse",
        "icons": "Icon theme",
        "pdf_reader": "Default PDF reader",
        "pdf_layout": "Reading mode",
        "pdf_zoom": "Default zoom",
        "pdf_dark": "Dark pages on open",
        "pdf_scroll": "Scroll step (px)",
        "pdf_remember": "Remember position",
        "pdf_toolbar": "Show toolbar",
        "pen_width": "Pen thickness (pt)",
        "files": "Default file manager",
        "picker_enabled": "Enable Yazi file picker",
        "picker_width": "Floating width (%)",
        "picker_height": "Floating height (%)",
        "picker_center": "Center window",
        "picker_preview": "Show previews",
        "picker_remember": "Remember last directory",
        "picker_hidden": "Show hidden files",
        "file_mouse": "Mouse navigation",
        "preview_width": "Preview width (%)",
        "show_preview": "Show previews",
        "show_parent": "Show parent folder",
        "confirm_trash": "Confirm moves to trash",
        "archive_paths": "Extraction paths",
        "extract_to": "Extract to",
        "terminal": "Terminal command",
        "terminal_font": "Font family",
        "external_only": "External devices only",
        "bt": "Bluetooth",
        "wifi": "Network",
        "cpu": "CPU",
        "ram": "Memory",
        "bg": "Background",
    }.get(k, k.replace("_", " ").capitalize())


class Center(QWidget, Panels):
    def __init__(self, page="Overview"):
        super().__init__()
        self.setObjectName("main")
        self.setWindowTitle("zdwm Control Center")
        self.setWindowIcon(QIcon(str(ROOT / "assets/zdwm.svg")))
        self.resize(1060, 700)
        self.setMinimumSize(770, 505)
        self.rev = store.revision()
        self.saved = load()
        self.c = copy.deepcopy(self.saved)
        self.jobs = set()
        self.page = ""
        self.serial = 0
        self.busy = False
        self.inputs = {}
        main = QHBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        side = box(margin=13, gap=13, role="side")
        side.setFixedWidth(221)
        logo = label("")
        logo.setPixmap(
            QPixmap(str(ROOT / "assets/zdwm.svg")).scaled(
                36, 36, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        )
        add(side, add(box(True, 4), logo, label("zdwm", "brand"), None))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search settings   Ctrl K")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search settings")
        self.index = {name: (name, None) for name in PATHS}
        self.index.update(
            {
                f"{pretty(k)}  ·  {page}": (page, k)
                for page, groups in PAGES.items()
                for fields in groups.values()
                for k in fields
            }
        )
        self.index.update(
            {
                "Shortcuts": ("Keyboard", None),
                "Typography": ("Appearance", "popup_font"),
                "Backup": ("Profiles", None),
                "Wi-Fi": ("Connections", None),
                "Bluetooth": ("Connections", None),
                "Updates": ("System", None),
                "Volume": ("Sound", None),
                "Window rules": ("Windows", None),
                "XBPS": ("Applications", None),
            }
        )
        comp = QCompleter(list(self.index), self)
        comp.setFilterMode(Qt.MatchContains)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        self.search.setCompleter(comp)
        comp.activated.connect(self.jump)
        self.search.returnPressed.connect(lambda: self.jump(self.search.text()))
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.setIconSize(QSize(18, 18))
        self.nav.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        for name in PATHS:
            self.nav.addItem(QListWidgetItem(name))
        add(
            side,
            self.search,
            self.nav,
            label("   Control Center    /    " + VERSION, "muted"),
        )
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.state = label("", "muted", True)
        self.report = button("Details", self.show_report)
        self.report.hide()
        self.apply_button = button("Apply", self.commit, "apply")
        self.cancel_button = button("Cancel", self.cancel)
        footer = add(
            box(True, 12, 9, "footer"),
            self.state,
            self.report,
            self.cancel_button,
            self.apply_button,
        )
        footer.layout().setStretch(0, 1)
        footer.setMinimumHeight(60)
        content = add(box(gap=0), self.scroll, footer)
        main.addWidget(side)
        main.addWidget(content, 1)
        self.nav.currentTextChanged.connect(self.open_page)
        self.navigate(page if page in PATHS else "Overview")
        for key, fn in [
            ("Ctrl+K", self.search.setFocus),
            ("Ctrl+S", self.commit),
            ("Ctrl+Z", self.cancel),
            ("Ctrl+R", self.reload),
        ]:
            QShortcut(QKeySequence(key), self, activated=fn)
        self.refresh()

    def jump(self, text):
        if not text:
            return
        choice = next(
            (s for s in self.index if s == text),
            next((s for s in self.index if text.lower() in s.lower()), None),
        )
        if not choice:
            return
        page, k = self.index[choice]
        self.search.clear()
        self.navigate(page)
        if k in self.inputs:
            self.inputs[k].setFocus()
            QTimer.singleShot(
                0,
                lambda: (
                    self.scroll.ensureWidgetVisible(self.inputs[k]) if k in self.inputs else None
                ),
            )

    def navigate(self, page):
        idx = list(PATHS).index(page)
        if self.nav.currentRow() == idx:
            self.open_page(page)
        else:
            self.nav.setCurrentRow(idx)

    def refresh(self, msg=""):
        dirty = self.c != self.saved
        self.apply_button.setEnabled(dirty and not self.busy)
        self.cancel_button.setEnabled(dirty and not self.busy)
        self.state.setText(
            msg
            if msg
            else "Unsaved changes"
            if dirty
            else "Changes saved"
            if os.getenv("ZDWM_SOCKET")
            else "Desktop changes apply at next zdwm login"
        )
        self.state.setToolTip(self.state.text())
        if self.diagram:
            self.diagram.update()

    def set(self, key, value):
        self.c[key] = value
        if self.page == "Appearance" and key in (*typography.CONTROLS, "arabic_font"):
            self.update_preview()
        self.refresh()

    def reload(self):
        if self.busy:
            return
        if self.c != self.saved and not self.ask("Discard the draft and read settings from disk?"):
            return
        try:
            self.rev = store.revision()
            self.saved = load()
            self.cancel()
        except Exception as e:
            self.error(e)

    def cancel(self):
        if self.busy:
            return
        self.c = copy.deepcopy(self.saved)
        self.open_page(self.page)
        self.refresh()

    def show_report(self):
        msg = QMessageBox(self)
        msg.setTextFormat(Qt.PlainText)
        msg.setWindowTitle("Theme integration")
        msg.setText(self.report.toolTip())
        msg.exec()

    def commit(self):
        if self.busy or self.c == self.saved:
            return
        try:
            cfg = validate(copy.deepcopy(self.c))
        except ValueError as e:
            return self.error(e)
        changed = [k for k in cfg if self.saved.get(k) != cfg[k]]
        if not self.ask("Apply these changes?", self.diff(cfg, self.saved)):
            return
        self.busy = True
        self.scroll.setEnabled(False)
        self.nav.setEnabled(False)
        self.search.setEnabled(False)

        def publish():
            rev = store.apply(cfg, self.rev)
            return rev, system.theme_report()

        def done(result):
            self.rev, (issues, details) = result
            self.saved = cfg
            self.c = copy.deepcopy(cfg)
            self.open_page(self.page)
            later = any(
                k
                in (
                    "startup",
                    "dunst",
                    "pipewire",
                    "tracker",
                    "copyq",
                    "touchpad",
                    "lid",
                    "gtk_theme",
                    "qt_theme",
                    "cursor",
                    "cursor_size",
                )
                for k in changed
            )
            self.report.setToolTip("\n".join(details))
            self.report.show()
            self.refresh(
                f"Saved · {len(issues)} integration issues"
                if issues
                else "Saved · next login for session options"
                if later or not os.getenv("ZDWM_SOCKET")
                else f"Applied · {details[0]}"
            )

        self.task(publish, done, writing=True)

    def diff(self, c, base=None):
        base = self.c if base is None else base
        return "\n".join(
            f"{pretty(k)}     {base.get(k)}   →   {v}" for k, v in c.items() if base.get(k) != v
        )

    def ask(self, text, detail=""):
        msg = QMessageBox(self)
        msg.setTextFormat(Qt.PlainText)
        msg.setWindowTitle("zdwm")
        msg.setText(text)
        if detail:
            msg.setDetailedText(detail)
            msg.setInformativeText(detail[:370] + ("…" if len(detail) > 370 else ""))
        msg.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        msg.setDefaultButton(QMessageBox.Cancel)
        return msg.exec() == QMessageBox.Ok

    def error(self, e):
        self.refresh("Could not complete the operation")
        alert = QMessageBox(self)
        alert.setTextFormat(Qt.PlainText)
        alert.setText(str(e)[:1000])
        alert.setWindowTitle("zdwm Control Center")
        alert.exec()

    def task(self, fn, callback=None, writing=False, quiet=False):
        job = Work(fn)
        self.jobs.add(job)
        serial = self.serial
        if not quiet:
            self.refresh("Applying…" if writing else "Working…")

        def finished(value, error):
            self.jobs.discard(job)
            if writing:
                self.busy = False
                self.scroll.setEnabled(True)
                self.nav.setEnabled(True)
                self.search.setEnabled(True)
            if self.serial != serial and not writing:
                if error and not quiet:
                    self.error(error)
                return
            if not quiet:
                self.refresh()
            if error:
                return self.error(error)
            if callback:
                try:
                    callback(value)
                except Exception as e:
                    self.error(e)

        job.done.finished.connect(finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def closeEvent(self, event):
        if self.busy or (self.c != self.saved and not self.ask("Discard unsaved preferences?")):
            event.ignore()
        else:
            self.serial += 1
            event.accept()

    def card(self, title, hint=""):
        card = add(box(margin=16, gap=11, role="card"), label(title, "heading"))
        if hint:
            add(card, label(hint, "muted", True))
        add(self.body, card)
        return card

    def reset(self):
        keys = [k for fields in PAGES.get(self.page, {}).values() for k in fields]
        keys.extend(
            {
                "Windows": ["rules"],
                "Startup": ["startup"],
                "Keyboard": ["bindings", "custom"],
                "Bar & workspaces": ["modules"],
            }.get(self.page, [])
        )
        if self.ask("Reset this page in the draft?", ", ".join(map(pretty, keys))):
            d = defaults()
            for k in keys:
                self.c[k] = d[k]
            self.open_page(self.page)
            self.refresh()

    def open_page(self, page):
        self.serial += 1
        self.page = page
        self.inputs = {}
        self.diagram = None
        if not self.busy:
            # A partial color typed by the user must never reach a Qt palette.
            import re

            for field in COLORS:
                if self.c[field] and not re.fullmatch("#[0-9a-fA-F]{6}", self.c[field]):
                    self.c[field] = self.saved[field]
                    self.refresh("Incomplete color reverted · use #RRGGBB")
        self.p = palette(self.c)
        self.setStyleSheet(style(self.c))
        for i, name in enumerate(PATHS):
            self.nav.item(i).setIcon(icon(name, self.p["primary" if name == page else "muted"]))
        self.body = box(margin=24, gap=14)
        header = add(box(True), label(page, "title"), None)
        if page in PAGES:
            add(header, button("Reset page", self.reset))
        elif page in ("Overview", "System", "Sound", "Connections"):
            add(header, button("Refresh", lambda: self.open_page(page)))
        add(self.body, header)
        self.scroll.setWidget(self.body)
        if page == "Overview":
            self.overview()
        if page == "Appearance":
            self.appearance()
        if page == "PDF Reader":
            add(
                self.body,
                label(
                    "F8  Edit or return     Ctrl+R  Dark pages     Tab  Index     F11  Fullscreen\n"
                    "H  Highlight     P  Pen     E  Erase     T  Note     U  Underline     S  Strike\n"
                    "V  Select     Delete  Remove     C  Color     1–9  Pinned colors     [ ]  Tool size\n"
                    "Shift+drag  Freehand highlight     Right-click eraser  Mode     Tab  Toolbar     Esc  Cancel\n"
                    "Ctrl+Z / Ctrl+Shift+Z  Undo / Redo     Ctrl+S / Ctrl+Shift+S  Save / Save As",
                    wrap=True,
                ),
            )
        if page == "File Picker":
            self.picker_actions()
        if page in ("File Manager", "Terminal"):
            self.application_actions(page)
        if page in ("Windows", "Bar & workspaces"):
            self.diagram = Diagram(self.c, page != "Windows")
            add(self.body, self.diagram)
        if page == "Keyboard":
            self.shortcuts()
        if page == "Applications":
            self.apps()
        if page == "Display":
            self.display()
        if page == "Sound":
            self.sound()
        if page == "Connections":
            self.connections()
        if page == "Profiles":
            self.profiles()
        if page == "System":
            self.maintenance()
        if page == "Startup":
            self.records("startup", "Startup commands")
        if page == "Power":
            self.power()
        if page == "Notifications":
            self.notifications()
        for title, fields in PAGES.get(page, {}).items():
            parent = self.card(title)
            for key, spec in fields.items():
                if key != "theme":
                    self.field(parent, key, spec)
            if title == "Typography":
                self.typography(parent)
        if page == "Windows":
            self.records("rules", "Window rules")
        if page == "Bar & workspaces":
            self.modules()
        if page == "Applications":
            self.packages()
        if page == "Startup":
            self.services()
        add(self.body, None)
        self.scroll.verticalScrollBar().setValue(0)

    def picker_actions(self):
        def restore():
            self.set("picker_enabled", False)
            self.open_page("File Picker")
            self.refresh("Apply to restore graphical dialogs")

        def trial(kind):
            parent = str(int(self.winId()))
            self.task(
                lambda: sp.check_output(
                    [ROOT / "bin/zdwm", "picker", kind, parent], text=True, timeout=600
                ).strip(),
                self.refresh,
            )

        card = self.card(
            "Test the desktop portal",
            "Tests use saved settings. No file is saved or sent. After first enabling, "
            "log in again and restart Firefox.",
        )
        add(
            card,
            add(
                box(True),
                button("Test single file", lambda: trial("single")),
                button("Test multiple files", lambda: trial("multiple")),
                None,
            ),
        )
        add(
            card,
            add(
                box(True),
                button("Test folder", lambda: trial("folder")),
                button("Test Save As", lambda: trial("save")),
                None,
            ),
        )
        add(card, add(box(True), button("Restore graphical file picker", restore), None))

    def application_actions(self, page):
        from . import files

        def open_app():
            try:
                sp.Popen(
                    ["zdwm", "launch", "terminal" if page == "Terminal" else "files"],
                    start_new_session=True,
                )
            except OSError as exc:
                self.error(exc)

        def edit_places():
            text, accepted = QInputDialog.getMultiLineText(
                self,
                "Bookmarks",
                "One existing folder per line · saved immediately",
                "\n".join(files.bookmarks()),
            )
            if accepted:
                try:
                    paths = [files.local(line) for line in text.splitlines() if line]
                    if any(not path.is_dir() for path in paths):
                        raise ValueError("Choose existing folders")
                    files.save_places([str(path) for path in paths])
                except (ValueError, OSError) as exc:
                    self.error(exc)

        def keys():
            source = ROOT / "config/yazi/keymap.toml"
            rows = tomllib.loads(source.read_text())["mgr"]["prepend_keymap"]
            lines = [
                "  ".join(row["on"] if isinstance(row["on"], list) else [row["on"]])
                + "    "
                + row["desc"]
                for row in rows
            ]
            QInputDialog.getItem(
                self,
                "File manager shortcuts",
                "F1 in Yazi lists all bindings. Alt+1–9 selects tabs. Delete moves to trash.",
                lines,
                0,
                False,
            )

        def clear():
            if self.ask("Clear cached Yazi preview images?"):
                self.task(
                    lambda: files.trim_cache(0),
                    lambda size: self.refresh(f"Cleared {size / 1048576:.1f} MiB"),
                )

        card = self.card(
            "Quick actions",
            "Open uses saved settings. New Yazi windows pick up changes after Apply."
            if page == "File Manager"
            else "Keep personal overrides below the managed include in kitty.conf.",
        )
        row = add(
            box(True), button("Open terminal" if page == "Terminal" else "Open files", open_app)
        )
        if page == "File Manager":
            add(
                row,
                button("Bookmarks", edit_places),
                button("Shortcuts", keys),
                button("Clear previews", clear),
            )
        add(card, add(row, None))

    def field(self, parent, key, spec):
        value = self.c[key]
        row = box(True)
        detail = add(box(gap=2), label(pretty(key)))
        reason = ""
        if key in DEPEND and not shutil.which(DEPEND[key]):
            reason = "Needs " + DEPEND[key]
        if key == "battery_alerts" and not list(Path("/sys/class/power_supply").glob("BAT*")):
            reason = "No battery detected"
        if key == "lid" and not list(Path("/proc/acpi/button/lid").glob("*/state")):
            reason = "No ACPI lid available"
        if reason or key in HELP:
            add(detail, label(reason or HELP[key], "muted", True))
        row.layout().addWidget(detail, 1)
        if key == "pdf_reader":
            from gi.repository import Gio

            from .pdf_config import ENTRY

            values = {"Zathura (zdwm)": "Zathura"}
            for app in Gio.AppInfo.get_all_for_type("application/pdf"):
                if app.get_id() and app.get_id() != ENTRY and app.get_name() not in values:
                    values[app.get_name()] = app.get_id()
            values["Leave system default"] = "Unmanaged"
            if value not in values.values():
                values[value] = value
            widget = combo(list(values), next(k for k, v in values.items() if v == value))
            widget.currentTextChanged.connect(lambda v: self.set(key, values[v]))
        elif key == "files":
            values = {"Yazi": "zdwm-files"}
            if shutil.which("dolphin"):
                values["Dolphin"] = "dolphin"
            if value not in values.values():
                values[value] = value
            widget = combo(list(values), next(k for k, v in values.items() if v == value))
            widget.currentTextChanged.connect(lambda v: self.set(key, values[v]))
        elif key == "popup_font":
            families = [typography.PRIMARY, typography.ALTERNATIVE]
            others = sorted((typography.installed() | {value}) - set(families))
            widget = combo(families + others, value)
            widget.setFixedWidth(230)
            widget.currentTextChanged.connect(lambda v: self.set(key, v))
        elif type(value) is bool:
            widget = Switch(value, self.p)
            widget.toggled.connect(lambda v: self.set(key, v))
        elif isinstance(spec, list):
            widget = combo(spec, value)
            widget.currentTextChanged.connect(lambda v: self.set(key, v))
            if key == "mode":
                widget.activated.connect(lambda *_: self.open_page("Appearance"))
        elif type(value) is int:
            widget = QSpinBox()
            if key == "popup_size":
                widget.setSuffix(" pt")
            widget.setRange(*spec[1:])
            widget.setValue(value)
            widget.setFixedWidth(96)
            widget.valueChanged.connect(lambda v: self.set(key, v))
            if spec[-1] <= 1200:
                slider = QSlider(Qt.Horizontal)
                slider.setFixedWidth(122)
                slider.setRange(*spec[1:])
                slider.setValue(value)
                slider.valueChanged.connect(widget.setValue)
                widget.valueChanged.connect(slider.setValue)
                slider.setDisabled(bool(reason))
                slider.setAccessibleName(pretty(key))
                add(row, slider)
        else:
            widget = QLineEdit(value)
            widget.setFixedWidth(201 if key not in COLORS and key != "wallpaper" else 140)
            widget.setClearButtonEnabled(True)
            widget.setPlaceholderText("Theme default" if key in COLORS else "Automatic")
            widget.textChanged.connect(lambda v: self.set(key, v))
            if key in COLORS:

                def choose():
                    color = QColorDialog.getColor(QColor(widget.text() or self.p["primary"]), self)
                    if color.isValid():
                        widget.setText(color.name())
                        if key == "accent":
                            self.open_page(self.page)

                add(row, button("Color", choose))
            if key == "wallpaper":

                def browse():
                    path, _ = QFileDialog.getOpenFileName(
                        self,
                        "Select wallpaper",
                        str(Path.home()),
                        "Images (*.png *.svg *.jpg *.jpeg *.webp)",
                    )
                    if path:
                        widget.setText(path)
                        self.open_page(self.page)

                add(row, button("Browse", browse))
        widget.setDisabled(bool(reason))
        widget.setAccessibleName(pretty(key))
        self.inputs[key] = widget
        add(parent, add(row, widget))

    def typography(self, parent):
        self.preview_family = label("", "muted", True)
        reset = button("Reset to defaults", self.reset_typography)
        reset.setAccessibleName("Reset popup typography to defaults")
        add(parent, add(box(True), label("Live preview", "heading"), None, reset))
        sample = box(margin=14, gap=8, role="sample")
        sample.setStyleSheet(
            f"QFrame#sample {{ background:{self.p['elevated']}; border-radius:9px; }}"
        )
        self.preview = {
            "title": label("Z  /  POWER"),
            "button": label("   Lock"),
            "body": label("Volume   68%"),
            "secondary": label("Keyboard   EN  ·  العربية"),
        }
        for role, color in (("title", "primary"), ("secondary", "muted")):
            self.preview[role].setStyleSheet(f"color:{self.p[color]}")
        add(sample, *self.preview.values())
        add(parent, sample, self.preview_family)
        self.update_preview()

    def update_preview(self):
        fonts = typography.resolve(self.c)
        for role, widget in self.preview.items():
            face = fonts[role]
            font = QFont()
            font.setFamilies(fonts["families"])
            font.setPixelSize(face["px"])
            weight = typography.WEIGHTS.index(face["weight"])
            font.setWeight(QFont.Weight(400 + weight * 100))
            widget.setFont(font)
        actual = QFontInfo(self.preview["body"].font()).family()
        self.preview_family.setText(f"Rendered with {actual}  ·  {self.c['dpi']} DPI")

    def reset_typography(self):
        base = defaults()
        for key in typography.CONTROLS:
            if key == "popup_size":
                self.inputs[key].setValue(base[key])
            else:
                self.inputs[key].setCurrentText(base[key])

    def overview(self):
        add(self.body, Scene(self.c, 155))
        actions = box(True)
        for name, page in [
            ("Change theme", "Appearance"),
            ("Wallpaper", "Appearance"),
            ("Shortcuts", "Keyboard"),
            ("Startup", "Startup"),
            ("System", "System"),
        ]:
            add(
                actions,
                button(
                    name,
                    lambda title=name, p=page: (
                        self.jump("Wallpaper  ·  Appearance")
                        if title == "Wallpaper"
                        else self.navigate(p)
                    ),
                ),
            )
        add(self.body, actions)
        info = self.card("At a glance")
        progress = label("Reading system information…", "muted")
        grid = QGridLayout()
        grid.setSpacing(12)
        add(info, progress)
        info.layout().addLayout(grid)

        def display(data):
            progress.hide()
            for i, (k, v) in enumerate(data.items()):
                w = label(v, "value", True)
                w.setToolTip(v)
                grid.addWidget(add(box(gap=3), label(k, "muted"), w), i // 3, i % 3)

        self.task(system.metrics, display, quiet=True)
        add(
            self.body,
            add(
                box(True),
                button("Run Doctor", self.doctor),
                button("Check updates", self.updates),
                button("Back up", self.backup),
                button("Restore", lambda: self.navigate("Profiles")),
            ),
        )

    def appearance(self):
        add(self.body, Scene(self.c, 146))
        grid = QGridLayout()
        for idx, name in enumerate(THEMES):

            def select(n=name):
                self.c.update(theme=n, accent="", mode="Automatic", wallpaper="")
                self.open_page("Appearance")
                self.refresh(
                    "Preview · Apply to save or Cancel to undo" if self.c != self.saved else ""
                )

            w = button(
                name.replace("-", " ").title(),
                select,
                "chosen" if name == self.c["theme"] else "theme",
            )
            w.setIcon(QIcon(pixmap(ROOT / "wallpapers" / (name + ".svg"), 160)))
            w.setIconSize(QSize(86, 48))
            grid.addWidget(w, idx // 2, idx % 2)
        self.body.layout().addLayout(grid)
        add(
            self.body,
            label(
                "Theme previews are local until you apply. Each theme includes its matching wallpaper.",
                "muted",
                True,
            ),
        )


def show(page):
    app = QApplication(["zdwm-control-center"])
    app.setApplicationName("zdwm-control-center")
    app.setDesktopFileName("zdwm-control-center")
    app.setStyle("Fusion")
    c = load()
    app.setFont(QFont(c["font"], c["font_size"]))
    w = Center(page)
    w.show()
    rc = app.exec()
    QThreadPool.globalInstance().waitForDone()
    return rc
