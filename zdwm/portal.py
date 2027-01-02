"""On-demand implementation of the XDG FileChooser backend, on the session bus."""

import contextlib
import os
import signal
import subprocess as sp
import time
from pathlib import Path

from gi.repository import Gio, GLib

from . import model
from .picker_config import INTERFACE

DESKTOP = "org.freedesktop.portal.Desktop"
BACKEND = "org.freedesktop.impl.portal.desktop.zdwm"
GTK = "org.freedesktop.impl.portal.desktop.gtk"
OBJECT = "/org/freedesktop/portal/desktop"
REQUEST = "org.freedesktop.impl.portal.Request"
PUBLIC = "org.freedesktop.portal.FileChooser"
BUS = "org.freedesktop.DBus"
V = GLib.Variant


def interface(name):
    xml = (Path("/usr/share/dbus-1/interfaces") / (name + ".xml")).read_text()
    return Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]


def reply(code, results=None):
    return V("(ua{sv})", (code, results or {}))


class Request:
    def __init__(self, server, sender, params, method, invocation):
        self.server, self.bus = server, server.bus
        self.sender, self.params, self.method, self.invocation = sender, params, method, invocation
        self.handle, _, self.parent, self.title, self.options = params.unpack()
        self.child = self.tmp = self.timer = self.forward = None
        self.registration = self.bus.register_object(self.handle, server.request_api, self.close)
        server.pending[self.handle] = self
        server.cancel_idle()

    def start(self):
        try:
            cfg = model.load()
            # Preserve specialized multi-save and extra application controls.
            if (
                not cfg["picker_enabled"]
                or self.method == "SaveFiles"
                or self.options.get("choices")
            ):
                self.forward = Gio.Cancellable()
                self.bus.call(
                    GTK,
                    OBJECT,
                    INTERFACE,
                    self.method,
                    self.params,
                    GLib.VariantType.new("(ua{sv})"),
                    Gio.DBusCallFlags.NONE,
                    2147483647,
                    self.forward,
                    self.graphical_done,
                )
                return
            import tempfile

            from . import picker

            self.tmp = tempfile.TemporaryDirectory(
                prefix="zdwm-picker-", dir=os.getenv("XDG_RUNTIME_DIR")
            )
            self.root = Path(self.tmp.name)
            self.child, self.settings = picker.launch(
                self.root, self.method, self.parent, self.title, self.options, cfg
            )
            self.deadline = time.monotonic() + 15
            self.timer = GLib.timeout_add(75, self.poll)
        except (ValueError, OSError, GLib.Error, sp.SubprocessError):
            self.finish(reply(2))

    def graphical_done(self, bus, result):
        try:
            response = bus.call_finish(result)
        except GLib.Error:
            response = reply(2)
        self.finish(response)

    def poll(self):
        try:
            status = self.child.poll()
            if status is None:
                if self.deadline and (self.root / "ready").is_file():
                    self.deadline = None
                if not self.deadline or time.monotonic() < self.deadline:
                    return True
                self.finish(reply(2))
                return False
            if status or not (self.root / "chosen").exists():
                self.finish(reply(1 if not status or (self.root / "ready").exists() else 2))
                return False
            from .picker import validate

            paths, selected = validate(self.root, self.settings)
            result = {"uris": V("as", [p.as_uri() for p in paths])}
            if selected:
                result["current_filter"] = V("(sa(us))", selected)
            if not self.settings["save"]:
                result["writable"] = V("b", False)
            if model.load()["picker_remember"]:
                from .store import write

                folder = paths[-1] if self.settings["directory"] else paths[-1].parent
                with contextlib.suppress(OSError, ValueError):
                    write(model.STATE / "picker-directory", os.fsencode(folder))
            self.finish(reply(0, result))
        except (OSError, ValueError, TypeError, GLib.Error):
            self.finish(reply(2))
        return False

    def close(self, bus, sender, path, iface, method, params, invocation):
        if sender != self.sender:
            return invocation.return_dbus_error(BUS + ".Error.AccessDenied", "Portal only")
        self.abort()
        invocation.return_value(None)

    def abort(self):
        if self.forward:
            self.forward.cancel()
            self.bus.call(
                GTK,
                self.handle,
                REQUEST,
                "Close",
                None,
                None,
                Gio.DBusCallFlags.NO_AUTO_START,
                2000,
                None,
            )
        self.finish(reply(1))

    def finish(self, response):
        if not self.registration:
            return
        self.bus.unregister_object(self.registration)
        self.registration = None
        self.server.pending.pop(self.handle)
        if self.timer:
            GLib.source_remove(self.timer)
        if self.child and self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(timeout=0.4)
            except sp.TimeoutExpired:
                self.child.kill()
                self.child.wait()
        if self.tmp:
            with contextlib.suppress(OSError):
                self.tmp.cleanup()
        self.invocation.return_value(response)
        self.server.when_idle()


class Backend:
    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus.set_exit_on_close(False)
        self.pending = {}
        self.loop = GLib.MainLoop()
        self.idle = self.name = None
        self.request_api = interface(REQUEST)
        self.bus.register_object(OBJECT, interface(INTERFACE), self.called)
        self.bus.signal_subscribe(
            BUS,
            BUS,
            "NameOwnerChanged",
            "/org/freedesktop/DBus",
            DESKTOP,
            Gio.DBusSignalFlags.NONE,
            self.owner_changed,
        )

    def cancel_idle(self):
        if self.idle is not None:
            GLib.source_remove(self.idle)
            self.idle = None

    def when_idle(self, *_):
        if not self.pending and self.idle is None:
            if self.name is None:
                self.loop.quit()
            else:
                self.idle = GLib.timeout_add(60_000, self.retire, priority=GLib.PRIORITY_LOW)
        return False

    def retire(self):
        self.idle = None
        if self.pending:
            return False
        # A manually started backend may not have a D-Bus service file.
        try:
            names = self.bus.call_sync(
                BUS,
                "/org/freedesktop/DBus",
                BUS,
                "ListActivatableNames",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            ).unpack()[0]
        except GLib.Error:
            return False
        if BACKEND not in names:
            return False
        # Release the name first so new calls activate a fresh instance.
        # Drain any calls already routed to this connection before exiting.
        Gio.bus_unown_name(self.name)
        self.name = None
        GLib.idle_add(self.when_idle, priority=GLib.PRIORITY_LOW)
        return False

    def owner_changed(self, bus, sender, path, iface, signal_name, params):
        _, old, _ = params.unpack()
        for req in list(self.pending.values()):
            if req.sender == old:
                req.abort()

    def called(self, bus, sender, path, iface, method, params, invocation):
        try:
            owner = bus.call_sync(
                BUS,
                "/org/freedesktop/DBus",
                BUS,
                "GetNameOwner",
                V("(s)", (DESKTOP,)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            if sender != owner.unpack()[0]:
                return invocation.return_dbus_error(BUS + ".Error.AccessDenied", "Portal only")
            Request(self, sender, params, method, invocation).start()
        except (GLib.Error, ValueError, OSError):
            invocation.return_value(reply(2))

    def run(self):
        def stop(*_):
            self.loop.quit()
            return False

        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, stop)
        self.bus.connect("closed", stop)
        self.name = Gio.bus_own_name_on_connection(
            self.bus, BACKEND, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, self.when_idle, stop
        )
        try:
            self.loop.run()
        finally:
            for request in list(self.pending.values()):
                request.abort()
            self.cancel_idle()
            if self.name is not None:
                Gio.bus_unown_name(self.name)


def test_dialog(kind, parent=0, options=None):
    """Exercise the public portal, including its asynchronous Response signal."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    method = "SaveFile" if kind == "save" else "OpenFile"
    args = dict(options or {})
    if kind in ("multiple", "folders"):
        args["multiple"] = V("b", True)
    if kind in ("folder", "folders"):
        args["directory"] = V("b", True)
    if kind == "save":
        args.setdefault("current_name", V("s", "Example.txt"))
    loop = GLib.MainLoop()
    result = []

    def received(bus, sender, path, iface, name, data):
        if path == request:
            result.extend(data.unpack())
            loop.quit()

    token = bus.signal_subscribe(
        DESKTOP,
        "org.freedesktop.portal.Request",
        "Response",
        None,
        None,
        Gio.DBusSignalFlags.NONE,
        received,
    )

    def expire():
        bus.call(
            DESKTOP,
            request,
            "org.freedesktop.portal.Request",
            "Close",
            None,
            None,
            Gio.DBusCallFlags.NO_AUTO_START,
            2000,
            None,
        )
        loop.quit()
        return False

    try:
        (request,) = bus.call_sync(
            DESKTOP,
            OBJECT,
            PUBLIC,
            method,
            V("(ssa{sv})", (f"x11:{parent:x}" if parent else "", "zdwm test", args)),
            None,
            Gio.DBusCallFlags.NONE,
            10000,
            None,
        ).unpack()
        timer = GLib.timeout_add_seconds(540, expire)
        loop.run()
        if result:
            GLib.source_remove(timer)
        return result or [2, {}]
    finally:
        bus.signal_unsubscribe(token)
