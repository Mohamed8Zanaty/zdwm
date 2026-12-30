"""Editors for structured preferences and explicit, capability-checked actions."""

import copy
import os
import re
import shutil
import subprocess as sp
from pathlib import Path

import tomli_w
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHeaderView,
    QInputDialog,
    QKeySequenceEdit,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
)

from . import audio as mixer
from . import store, system
from .bindings import ACTIONS, entries
from .model import (
    DATA,
    HOME,
    MODULES,
    PROFILES,
    ROOT,
    STATE,
    defaults,
    imported,
    load,
    portable,
    require,
    validate,
)
from .system import output, probe
from .widgets import add, box, button, combo, label


def table(headings, height=230):
    t = QTableWidget(0, len(headings))
    t.setHorizontalHeaderLabels(headings)
    t.setMinimumHeight(height)
    t.verticalHeader().hide()
    t.setShowGrid(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    return t


def fill(t, rows):
    t.setRowCount(0)
    for i, row in enumerate(rows):
        t.insertRow(i)
        for j, value in enumerate(row):
            item = QTableWidgetItem(str(value))
            item.setToolTip(str(value))
            t.setItem(i, j, item)
    if t.rowCount():
        t.selectRow(0)


def edit(parent, title, fields, record=False):
    dlg = QDialog(parent)
    dlg.setMinimumWidth(445)
    dlg.setWindowTitle(title)
    form = QFormLayout(dlg)
    widgets = {}
    for k, v in fields.items():
        if type(v) is bool:
            w = QCheckBox()
            w.setChecked(v)
        elif type(v) is int:
            w = QSpinBox()
            w.setRange(*{"monitor": (-1, 31), "workspace": (0, 9), "delay": (0, 600)}[k])
            w.setValue(v)
        else:
            w = QLineEdit(v)
        form.addRow(
            {
                "workspace": "Workspace (0 follows focus)",
                "monitor": "Monitor (−1 follows focus)",
                "delay": "Delay in seconds",
                "match": "WM_CLASS contains",
                "key": "Shortcut",
                "command": "Program and arguments",
            }.get(k, k.title()),
            w,
        )
        widgets[k] = w
    if record:
        recorder = QKeySequenceEdit()
        recorder.setMaximumSequenceLength(1)

        def captured(seq):
            name = seq.toString()
            if not name:
                return
            parts = name.split("+")
            key = parts[-1]
            key = {
                ",": "comma",
                ".": "period",
                "Space": "space",
                "Esc": "Escape",
                "Enter": "Return",
                "PgUp": "Prior",
                "PgDown": "Next",
                "Del": "Delete",
                "Ins": "Insert",
                "Volume Up": "XF86AudioRaiseVolume",
                "Volume Down": "XF86AudioLowerVolume",
                "Volume Mute": "XF86AudioMute",
            }.get(key, key.lower() if len(key) == 1 else key)
            widgets["key"].setText(
                "+".join([*("Super" if m == "Meta" else m for m in parts[:-1]), key])
            )

        recorder.keySequenceChanged.connect(captured)
        form.addRow("Record a combination", recorder)
        form.addRow(
            label(
                "Clear Shortcut to disable. Already grabbed keys may open an app. Type the chord directly in that case.",
                "muted",
                True,
            )
        )
    controls = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    controls.accepted.connect(dlg.accept)
    controls.rejected.connect(dlg.reject)
    form.addRow(controls)
    if dlg.exec():
        return {
            k: w.isChecked()
            if isinstance(w, QCheckBox)
            else w.value()
            if isinstance(w, QSpinBox)
            else w.text().strip()
            for k, w in widgets.items()
        }


class Panels:
    def report(self, title, text):
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(680, 455)
        area = QPlainTextEdit(str(text) or "No results")
        area.setReadOnly(True)
        from PySide6.QtWidgets import QVBoxLayout

        layout = QVBoxLayout(dlg)
        layout.addWidget(area)
        layout.addWidget(button("Close", dlg.accept))
        dlg.exec()

    def stage(self, draft, review=False):
        try:
            cfg = validate(draft)
        except (ValueError, OSError) as exc:
            return self.error(exc)
        if review and not self.ask("Load into your draft?", self.diff(cfg)):
            return
        self.c = cfg
        self.open_page(self.page)
        self.refresh()

    def shortcuts(self):
        card = self.card(
            "Keyboard shortcuts",
            "Search, select a row and edit its X11 combination. Fn is normally handled by firmware.",
        )
        search = QLineEdit()
        search.setPlaceholderText("Search shortcuts")
        groups = combo(
            ["All groups", *dict.fromkeys(g for g, _, _ in entries(self.c)), "Custom"]
            if not self.c["custom"]
            else ["All groups", *dict.fromkeys(g for g, _, _ in entries(self.c))]
        )
        add(card, add(box(True), search, groups))
        view = table(["Action", "Group", "Shortcut"], 280)
        add(card, view)
        found = []

        def refresh():
            found.clear()
            for i, (group, name, key) in enumerate(entries(self.c)):
                if groups.currentIndex() and groups.currentText() != group:
                    continue
                if search.text().lower() not in f"{group} {name} {key}".lower():
                    continue
                found.append((i, group, name, key))
            names = {
                "File manager": "Files · "
                + ("Yazi" if self.c["files"] == "zdwm-files" else self.c["files"]),
                "Terminal": "Terminal · " + self.c["terminal"],
            }
            fill(
                view,
                [
                    (names.get(name, name), group, key or "Disabled")
                    for _, group, name, key in found
                ],
            )

        def modify(mode):
            d = copy.deepcopy(self.c)
            if mode == "Add":
                item = edit(self, "Custom shortcut", dict(command="", key=""), True)
                if not item:
                    return
                d["custom"].append(item)
            else:
                if view.currentRow() < 0:
                    return
                i, _group, name, key = found[view.currentRow()]
                custom = i >= len(ACTIONS)
                if mode == "Reset":
                    if custom:
                        d["custom"].pop(i - len(ACTIONS))
                    else:
                        d["bindings"].pop(name, None)
                else:
                    if mode == "Disable":
                        item = {"key": ""}
                    else:
                        item = edit(
                            self,
                            "Edit shortcut",
                            dict(command=name, key=key) if custom else dict(key=key),
                            True,
                        )
                    if not item:
                        return
                    if custom:
                        d["custom"][i - len(ACTIONS)].update(item)
                    else:
                        d["bindings"][name] = item["key"]
            self.stage(d)

        def transfer(save):
            try:
                if save:
                    path = QFileDialog.getSaveFileName(self, "Export bindings", "shortcuts.toml")[0]
                    if path:
                        require(not Path(path).exists(), "Choose a new file")
                        store.write(Path(path), tomli_w.dumps({"bindings": self.c["bindings"]}))
                else:
                    path = QFileDialog.getOpenFileName(self, "Import bindings")[0]
                    if path:
                        import tomllib

                        data = tomllib.loads(Path(path).read_text())
                        require(
                            set(data) == {"bindings"},
                            "Only built-in shortcut mappings are portable",
                        )
                        self.stage(self.c | data, True)
            except (OSError, ValueError) as e:
                self.error(e)

        search.textChanged.connect(refresh)
        groups.currentIndexChanged.connect(refresh)
        view.cellDoubleClicked.connect(lambda *_: modify("Edit"))
        refresh()
        add(
            card,
            add(
                box(True),
                *(
                    button(k, lambda action=k: modify(action))
                    for k in ["Edit", "Disable", "Reset", "Add"]
                ),
                None,
                button("Import", lambda: transfer(False)),
                button("Export", lambda: transfer(True)),
            ),
        )
        add(
            card,
            label(
                "Reset removes custom entries. Imports and exports cover built-in actions only.",
                "muted",
                True,
            ),
        )

    def records(self, key, title):
        rules = key == "rules"
        initial = (
            dict(match="", workspace=0, floating=False, monitor=-1)
            if rules
            else dict(command="", enabled=True, delay=0)
        )
        card = self.card(
            title,
            "Rules apply to newly opened windows. Zero follows the active workspace."
            if rules
            else "Launch a program or executable script after login. Arguments use shell-style quotes without shell evaluation.",
        )
        view = table(
            ["Class", "Workspace", "Floating", "Monitor"]
            if rules
            else ["Command", "Enabled", "Delay"],
            145,
        )
        fill(view, [[row[k] for k in initial] for row in self.c[key]])

        def change(action):
            i = view.currentRow()
            if i < 0 and action != "Add":
                return
            d = copy.deepcopy(self.c)
            if action == "Remove":
                if not self.ask("Remove this entry from the draft?", str(d[key][i])):
                    return
                d[key].pop(i)
            else:
                value = edit(self, title, initial if action == "Add" else d[key][i])
                if not value:
                    return
                if action == "Add":
                    d[key].append(value)
                else:
                    d[key][i] = value
            self.stage(d)

        add(
            card,
            view,
            add(
                box(True),
                *(button(s, lambda a=s: change(a)) for s in ("Add", "Edit", "Remove")),
                None,
            ),
        )

    def modules(self):
        parent = self.card(
            "Status modules", "Modules appear left to right. Untick to hide. Drag to reorder."
        )
        view = QListWidget()
        view.setMinimumHeight(300)
        view.setDragDropMode(QAbstractItemView.InternalMove)
        for name in self.c["modules"] + [v for v in MODULES if v not in self.c["modules"]]:
            view.addItem(name)
            view.item(view.count() - 1).setCheckState(
                Qt.Checked if name in self.c["modules"] else Qt.Unchecked
            )

        def refresh(*args):
            self.set(
                "modules",
                [
                    view.item(i).text()
                    for i in range(view.count())
                    if view.item(i).checkState() == Qt.Checked
                ],
            )

        view.itemChanged.connect(refresh)
        view.model().rowsMoved.connect(refresh)
        add(parent, view)

    def tool(self, parent, title, args, needs=()):
        missing = [str(v) for v in [args[0], *needs] if not shutil.which(str(v))]

        def spawn():
            try:
                child = sp.Popen(args, start_new_session=True)

                def started():
                    try:
                        rc = child.wait(timeout=0.7)
                    except sp.TimeoutExpired:
                        return
                    require(rc == 0, title + " could not start. Check the session log.")

                self.task(started, quiet=True)
            except OSError as e:
                self.error(e)

        b = button(title, spawn)
        b.setDisabled(bool(missing))
        add(parent, b)
        if missing:
            add(parent, label("Unavailable · install " + ", ".join(missing), "muted", True))
        return b

    def apps(self):
        parent = self.card(
            "Installed applications",
            "Open an entry with GIO or register a local, executable AppImage.",
        )
        search = QLineEdit()
        search.setPlaceholderText("Search apps and categories")
        listing = table(["Application", "Category", "Status"])
        add(parent, search, listing)
        apps = []
        filtered = []

        def refresh():
            filtered[:] = [
                row for row in apps if search.text().lower() in " ".join(row[:2]).lower()
            ]
            fill(
                listing,
                [
                    (name, cat[:18], "Broken" if not ok else "Hidden" if hidden else "Ready")
                    for name, cat, path, ok, hidden in filtered
                ],
            )

        def ready(rows):
            apps[:] = rows
            refresh()

        def launch():
            i = listing.currentRow()
            if i < 0:
                return
            path = filtered[i][2]
            self.task(lambda: output("gio", "launch", path))

        def register():
            path = QFileDialog.getOpenFileName(
                self, "Choose a trusted AppImage", str(HOME), "AppImage (*.AppImage *.appimage)"
            )[0]
            if not path:
                return
            try:
                require(
                    os.access(path, os.X_OK) and path.isprintable(), "Choose an executable AppImage"
                )
                dest = (
                    DATA.parent
                    / "applications"
                    / ("zdwm-" + store.digest(path.encode())[:16] + ".desktop")
                )
                require(not dest.exists(), "Already registered")
                safe = path.replace("%", "%%").replace("\\", "\\\\\\\\")
                for char in '"`$':
                    safe = safe.replace(char, "\\\\" + char)
                text = f'[Desktop Entry]\nName={Path(path).stem}\nType=Application\nExec="{safe}"\nIcon=application-x-executable\nCategories=Utility;\n'
                if self.ask("Create this launcher?", text):
                    store.write(dest, text)
                    self.open_page("Applications")
            except (OSError, ValueError) as e:
                self.error(e)

        def visibility():
            i = listing.currentRow()
            if i < 0:
                return
            name, _, src, _, hidden = filtered[i]
            dst = DATA.parent / "applications" / src.name
            try:
                marker = "# Managed by zdwm\n"
                text = src.read_text()
                require(
                    not dst.exists()
                    or text.startswith(marker)
                    or src.name.startswith("zdwm-")
                    and src == dst,
                    "A user override exists. It will be preserved.",
                )
                if not self.ask(
                    ("Show " if hidden else "Hide ") + name + " in the launcher?", str(dst)
                ):
                    return
                if dst.exists():
                    store.write(
                        STATE / "entries" / (store.digest(text.encode()) + ".desktop"), text
                    )
                text = re.sub(r"(?m)^NoDisplay=.*\n", "", text.removeprefix(marker))
                store.write(
                    dst,
                    marker
                    + text.replace(
                        "[Desktop Entry]",
                        "[Desktop Entry]\nNoDisplay=" + str(not hidden).lower(),
                        1,
                    ),
                )
                self.open_page("Applications")
            except (OSError, ValueError) as e:
                self.error(e)

        search.textChanged.connect(refresh)
        listing.cellDoubleClicked.connect(lambda *_: launch())
        self.task(lambda: list(system.programs()), ready, quiet=True)
        add(
            parent,
            add(
                box(True),
                button("Launch", launch),
                button("Show / hide", visibility),
                button("Add AppImage", register),
                None,
            ),
        )

    def packages(self):
        card = self.card(
            "Void packages",
            "Enter a package name. XBPS previews the transaction before any authorization prompt.",
        )
        name = QLineEdit()
        name.setPlaceholderText("Package name")
        result = QPlainTextEdit()
        result.setReadOnly(True)
        result.setMinimumHeight(180)

        def execute(action):
            n = name.text().strip()
            try:
                require(
                    re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,90}", n),
                    "Enter a valid package name",
                )
                if action == "Search":
                    return self.task(lambda: output("xbps-query", "-Rs", n), result.setPlainText)
                if action == "Info":
                    return self.task(
                        lambda: (
                            "Installed  "
                            + (probe("xbps-query", "-p", "pkgver", n) or "No")
                            + "\n"
                            + output("xbps-query", "-R", n)
                        ),
                        result.setPlainText,
                    )
                cmd = system.packages(action, n)

                def confirm(text):
                    result.setPlainText(text)
                    if text == "No changes" or not self.ask(f"{action} {n}?", text):
                        return
                    # Keep the authoritative second XBPS prompt on a terminal.
                    sp.Popen(["kitty", "--hold", "sudo", *cmd], start_new_session=True)

                self.task(lambda: output(cmd[0], "-n", *cmd[1:]), confirm)
            except (OSError, ValueError) as e:
                self.error(e)

        row = box(True)
        for action in ("Search", "Info", "Install", "Update", "Remove"):
            b = button(action, lambda s=action: execute(s))
            if action in ("Install", "Update", "Remove") and not all(
                shutil.which(k) for k in ("kitty", "sudo", "xbps-remove", "xbps-install")
            ):
                b.setEnabled(False)
                b.setToolTip("Requires sudo, Kitty and XBPS")
            add(row, b)
        add(card, name, row, result)

    def services(self):
        parent = self.card(
            "System services · read only",
            "runit services are separate from user processes. Startup changes take effect at login.",
        )
        state = label("Reading runit…", "muted", True)
        add(parent, state)

        def get():
            return (
                "\n".join(
                    probe("sv", "status", s) or s.name + " · status unavailable"
                    for s in sorted(Path("/var/service").glob("*"))
                )
                or "No runit service directory found"
            )

        self.task(get, state.setText, quiet=True)

    def display(self):
        card = self.card(
            "Connected displays",
            "Change mode, refresh rate, primary output, rotation or arrangement. Unconfirmed changes revert automatically.",
        )
        info = label("Reading XRandR…", "muted", True)
        add(card, info)
        self.task(
            lambda: probe("xrandr", "--listmonitors") or "XRandR is unavailable",
            info.setText,
            quiet=True,
        )
        self.tool(
            card, "Configure displays", [ROOT / "scripts/emerald-displays.py"], ["xrandr", "rofi"]
        )
        if shutil.which("brightnessctl") and list(Path("/sys/class/backlight").glob("*")):
            self.level(card, "Brightness", ["brightnessctl", "-c", "backlight", "set"], [], False)
        else:
            add(
                card, label("Brightness needs a backlight device and brightnessctl.", "muted", True)
            )
        if shutil.which("redshift"):
            for k, v in [("Night light · 4200 K", "4200"), ("Reset color temperature", "6500")]:
                add(
                    card,
                    button(
                        k, lambda temp=v: self.task(lambda: output("redshift", "-P", "-O", temp))
                    ),
                )
        else:
            add(card, label("Install redshift for night light.", "muted"))

    def level(self, card, name, args, mute, audio=True):
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0 if audio else 1, 100)
        slider.setEnabled(False)
        value = label("Reading…", "muted")

        def update():
            if audio:
                return mixer.volume("SOURCE" in args[-1])
            return probe("brightnessctl", "-c", "backlight", "-m")

        def read(text):
            m = text if audio else re.search(r",(\d+)%", text)
            if not m:
                value.setText("Unavailable")
                row.setEnabled(False)
                return
            row.setEnabled(True)
            n = m[0] if audio else int(m[1])
            slider.setMaximum(max(100, n))
            slider.setValue(n)
            slider.setEnabled(True)
            value.setText("Muted" if audio and m[1] else f"{n}%")

        def save(cmd):
            def change():
                if audio:
                    mixer.change("mute" if cmd == mute else "volume", cmd[-1], "SOURCE" in cmd[-2])
                else:
                    output(*cmd)
                return update()

            self.task(change, read)

        slider.valueChanged.connect(lambda n: value.setText(f"{n}%"))
        slider.sliderReleased.connect(lambda: save([*args, f"{slider.value()}%"]))
        row = add(
            box(True),
            label(name),
            slider,
            value,
            button("Set", lambda: save([*args, f"{slider.value()}%"])),
        )
        if mute:
            add(row, button("Mute / unmute", lambda: save(mute)))
        row.setEnabled(False)
        add(card, row)
        self.task(update, read, quiet=True)

    def sound(self):
        card = self.card(
            "PipeWire mixer", "These controls affect the current audio server immediately."
        )
        if not (shutil.which("wpctl") or shutil.which("pactl")):
            add(card, label("Install wpctl or pactl for mixer controls."))
            return
        for name, dev in [
            ("Output", "@DEFAULT_AUDIO_SINK@"),
            ("Microphone", "@DEFAULT_AUDIO_SOURCE@"),
        ]:
            self.level(
                card, name, ["wpctl", "set-volume", dev], ["wpctl", "set-mute", dev, "toggle"]
            )
        listing = QPlainTextEdit()
        listing.setReadOnly(True)
        listing.setMinimumHeight(215)
        add(card, listing)
        devices = combo([])
        devices.setMinimumWidth(170)

        def ready(text):
            listing.setPlainText(text or "No PipeWire server available.")
            group = ""
            for s in text.split("Video", 1)[0].splitlines():
                m = re.search(r"(Sinks|Sources|Filters|Streams|Devices):", s)
                if m:
                    group = m[1]
                item = re.search(r"(\d+)\.\s+(.+)", s)
                if item and group in ("Sinks", "Sources"):
                    devices.addItem(f"{group} · {item[2][:38]}", item[1])
            choose.setEnabled(bool(devices.count()))

        def select():
            n = devices.currentData()
            if n:
                self.task(
                    lambda: output("wpctl", "set-default", n), lambda _: self.open_page("Sound")
                )

        choose = button("Set default", select)
        choose.setDisabled(True)
        add(card, add(box(True), devices, choose))
        self.task(lambda: probe("wpctl", "status"), ready, quiet=True)
        self.tool(card, "Per-application volume and devices", ["pavucontrol"])

    def connections(self):
        for title, cmd, script, needs in [
            (
                "NetworkManager",
                ["nmcli", "device", "status"],
                "network",
                ["nmcli", "rofi", "kitty"],
            ),
            (
                "Bluetooth · BlueZ",
                ["bluetoothctl", "devices", "Connected"],
                "bluetooth",
                ["bluetoothctl", "rofi"],
            ),
        ]:
            parent = self.card(title)
            info = label("Reading devices…", "muted", True)
            add(parent, info)
            self.task(
                lambda argv=cmd: probe(*argv) or "No connection or service available",
                info.setText,
                quiet=True,
            )
            self.tool(
                parent,
                "Manage Wi-Fi" if script == "network" else "Pair and manage devices",
                [ROOT / "scripts" / f"emerald-{script}.py"],
                needs,
            )
        self.tool(
            self.card("Connection profiles"),
            "Edit Ethernet and network profiles",
            ["nm-connection-editor"],
        )

    def notifications(self):
        card = self.card("Notification center", "Test and history use the running Dunst instance.")
        self.tool(
            card, "Open history", [ROOT / "scripts/emerald-notifications.py"], ["dunstctl", "rofi"]
        )
        self.tool(
            card,
            "Send test notification",
            ["notify-send", "-a", "Emerald", "zdwm", "Notifications are working"],
            ["dunstctl"],
        )

    def power(self):
        card = self.card(
            "Power & session", "Power actions ask for confirmation in the session menu."
        )
        status = label("Reading power supply…", "muted", True)
        add(card, status)

        def battery():
            import runpy

            b, st, eta, h, w = runpy.run_path(str(ROOT / "scripts/emerald-battery.py"))["sample"]()
            return " · ".join(filter(None, [f"{b}%" if b >= 0 else "", st, eta, h, w]))

        self.task(battery, status.setText, quiet=True)
        self.tool(
            card, "Battery and power profiles", [ROOT / "scripts/emerald-battery.py"], ["rofi"]
        )
        self.tool(card, "Open power menu", [ROOT / "scripts/power.sh"], ["rofi", "loginctl"])

    def doctor(self):
        def report(result):
            issues, notes = result
            self.report("zdwm Doctor", "\n".join([*(issues or ["Core checks passed"]), "", *notes]))

        self.task(system.doctor, report)

    def updates(self):
        self.task(
            lambda: output("xbps-install", "-nu"),
            lambda text: self.report("Updates in the local XBPS index", text),
        )

    def maintenance(self):
        parent = self.card("System information")
        view = QPlainTextEdit()
        view.setMinimumHeight(245)
        view.setReadOnly(True)
        view.setPlainText("Reading hardware and package versions…")
        self.task(system.info, view.setPlainText, quiet=True)
        add(
            parent,
            view,
            add(
                box(True),
                button("Run Doctor", self.doctor),
                button("Check updates", self.updates),
                button(
                    "Largest packages",
                    lambda: self.task(system.largest, lambda s: self.report("Installed size", s)),
                ),
            ),
        )
        actions = self.card(
            "Maintenance", "Doctor only inspects files. Regeneration keeps an automatic backup."
        )

        def logs():
            log = STATE / "session.log"
            self.report(
                "Session log",
                log.read_text(errors="replace")[-12000:] if log.exists() else "No session log yet.",
            )

        def repair():
            if self.ask("Rebuild generated files from saved preferences?", str(store.GEN)):
                self.task(
                    lambda: output(ROOT / "bin/zdwm", "doctor", "--fix", "--yes"),
                    lambda s: self.report("Doctor", s),
                )

        add(
            actions,
            add(box(True), button("Session log", logs), button("Regenerate settings", repair)),
        )
        self.tool(actions, "Open System Settings", ["systemsettings"])

    def backup(self):
        self.task(store.backup, lambda p: self.refresh("Backup saved · " + p.stem[:15]))

    def profiles(self):
        card = self.card(
            "Profiles",
            "Combine wallpaper, theme, keyboard, layout and notification preferences. Commands and startup entries stay on this machine.",
        )
        saved = combo([s.stem for s in sorted(PROFILES.glob("*.toml"))])

        def action(name):
            try:
                if name == "Save as":
                    text, ok = QInputDialog.getText(self, "New profile", "Name")
                    if ok:
                        store.save_profile(text, self.c)
                        self.open_page("Profiles")
                elif name == "Export":
                    path = QFileDialog.getSaveFileName(self, "Export preferences", "zdwm.toml")[0]
                    if path:
                        require(not Path(path).exists(), "Choose a new file")
                        store.write(Path(path), tomli_w.dumps(portable(validate(self.c))))
                        self.refresh("Profile exported")
                else:
                    path = (
                        QFileDialog.getOpenFileName(self, "Import profile")[0]
                        if name == "Import"
                        else store.profile(saved.currentText())
                    )
                    if path:
                        self.stage(imported(Path(path), self.c), True)
            except (ValueError, OSError) as e:
                self.error(e)

        add(
            card,
            saved,
            add(
                box(True),
                *(
                    button(k, lambda v=k: action(v))
                    for k in ["Save as", "Load", "Export", "Import"]
                ),
            ),
        )
        history = self.card(
            "Configuration history", "Restores open in preview. Apply to save the selection."
        )
        choices = QListWidget()

        def update():
            choices.clear()
            choices.addItems([p.name for p in store.history()])
            if choices.count():
                choices.setCurrentRow(0)

        update()

        def restore():
            if not choices.currentItem():
                return self.refresh("Create a backup first")
            try:
                self.stage(load(store.HISTORY / choices.currentItem().text()), True)
            except (ValueError, OSError) as e:
                self.error(e)

        add(
            history,
            choices,
            add(
                box(True),
                button("Back up now", lambda: self.task(store.backup, lambda _: update())),
                button("Preview restore", restore),
                button("Restore defaults", lambda: self.stage(defaults(), True)),
            ),
        )
