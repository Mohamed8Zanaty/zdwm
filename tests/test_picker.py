"""Picker invariants that do not need a display or the user's session bus."""

import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from zdwm import model, picker, picker_config, render


class Selection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "محاضرة # %?\nCafé.txt"
        self.file.touch()
        self.settings = dict(multiple=False, save=False, directory=False, filters=[])

    def select(self, *items, index=0, overwrite=False):
        names = list(map(os.fsencode, items))
        (self.root / "chosen").write_bytes(b"\n".join(names))
        prefix = [str(index).encode(), b"yes" if overwrite else b"no"]
        (self.root / "intent").write_bytes(b"\0".join(prefix + names))

    def test_boundary_and_stale_output(self):
        self.select(self.file)
        paths, selected = picker.validate(self.root, self.settings)
        self.assertEqual(paths, [self.file])
        self.assertIsNone(selected)
        self.assertIn("%23%20%25%3F%0ACaf%C3%A9", paths[0].as_uri())
        (self.root / "chosen").write_bytes(b"/unrelated")
        with self.assertRaises(ValueError):
            picker.validate(self.root, self.settings)

    def test_type_and_count(self):
        other = self.root / "other"
        other.touch()
        for items in [(self.root,), (other, self.file), (other, other), ("relative",)]:
            self.select(*items)
            with self.assertRaises(ValueError):
                picker.validate(self.root, self.settings)
        self.select(self.file, other)
        self.assertEqual(len(picker.validate(self.root, dict(self.settings, multiple=True))[0]), 2)
        self.select(self.file)
        with self.assertRaises(ValueError):
            picker.validate(self.root, dict(self.settings, directory=True))

    def test_filter_and_overwrite(self):
        item = ("Text files", [(1, "text/plain")])
        opts = dict(self.settings, save=True, filters=[item])
        self.select(self.file, index=1)
        with self.assertRaises(ValueError):
            picker.validate(self.root, opts)
        self.select(self.file, index=1, overwrite=True)
        self.assertEqual(picker.validate(self.root, opts), ([self.file], item))
        self.select(self.root / "new.png", index=1)
        with self.assertRaises(ValueError):
            picker.validate(self.root, opts)
        self.assertTrue(picker.matches(self.file, [(0, "*.[Tt][Xx][Tt]")]))

    def test_initial_folder_and_name(self):
        with patch.object(model, "STATE", self.root), patch.object(model, "HOME", self.root):
            last = self.root / "external storage"
            last.mkdir()
            (self.root / "picker-directory").write_bytes(os.fsencode(last))
            self.assertEqual(picker.initial({}, True), (last, ""))
            self.assertEqual(picker.initial({}, False), (self.root, ""))
            opts = {"current_folder": os.fsencode(self.root) + b"\0", "current_name": "../unsafe"}
            self.assertEqual(picker.initial(opts, True), (self.root, ""))
            opts["current_name"] = "التقرير ١.pdf"
            self.assertEqual(picker.initial(opts, True), (self.root, opts["current_name"]))
            self.assertEqual(picker.parent_id("x11:0x23f"), 0x23F)
            self.assertEqual(picker.parent_id("x11:0x23f bad"), 0)


class Configuration(unittest.TestCase):
    def test_preserve_other_interfaces_and_restore(self):
        original = """[preferred]
default=gtk
org.freedesktop.impl.portal.Screenshot=kde
org.freedesktop.impl.portal.FileChooser=kde;gtk
org.freedesktop.impl.portal.Print=gtk
"""
        enabled = picker_config.portal_config(original, True)
        self.assertIn(picker_config.ROUTE, enabled)
        self.assertIn("Screenshot=kde", enabled)
        self.assertEqual(enabled, picker_config.portal_config(enabled, True))
        self.assertEqual(original, picker_config.portal_config(enabled, False))

    def test_toolkits_and_firefox(self):
        prior = 'user_pref("other", true);\n'
        enabled = picker_config.firefox_config(prior, True, "0")
        self.assertTrue(enabled.startswith(prior))
        self.assertEqual(picker_config.firefox_config(enabled, True, "1"), enabled)
        self.assertIn('file-picker", 0)', picker_config.firefox_config(enabled, False, "1"))
        before = "[Appearance]\nstyle=Fusion\nstandard_dialogs=default\n"
        qt = picker_config.qt_dialogs(before, True)
        self.assertIn("standard_dialogs=xdgdesktopportal", qt)
        self.assertEqual(picker_config.qt_dialogs(qt, False), before)
        other = before.replace("default", "kde")
        self.assertEqual(picker_config.qt_dialogs(other, True), other)

    def test_picker_profile_isolated(self):
        c = dict(model.defaults(), picker_hidden=True, picker_preview=False, picker_width=48)
        data = render.render(c, "test")
        mgr = tomllib.loads(data["picker/yazi.toml"])["mgr"]
        self.assertTrue(mgr["show_hidden"])
        self.assertFalse(mgr["ratio"][-1])
        self.assertFalse(tomllib.loads(data["yazi/yazi.toml"])["mgr"]["show_hidden"])
        self.assertIn("app:quit", data["picker/keymap.toml"])
        self.assertNotIn("plugin desktop open", data["picker/keymap.toml"])
        self.assertIn("48 65 1", data["wm"])
        self.assertIn("zdwm-yazi-picker", data["picom.conf"])
        with self.assertRaises(ValueError):
            model.validate(dict(c, picker_height=101))
