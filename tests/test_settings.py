"""Run under unittest. Never edit the developer's real configuration."""

import json
import os
import runpy
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

import tomli_w

from zdwm import bindings, model, render, store, system, typography


class Settings(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="home with spaces ")
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        self.cfg = home / "config/zdwm"
        self.state = home / "state/zdwm"
        self.file = self.cfg / "config.toml"
        self.gen = self.cfg / "generated"
        for module in (model, store, render):
            for k, v in dict(
                HOME=home,
                CONFIG=self.cfg,
                STATE=self.state,
                PROFILES=self.cfg / "profiles",
                HISTORY=self.state / "history",
                FILE=self.file,
                GEN=self.gen,
            ).items():
                if hasattr(module, k):
                    p = patch.object(module, k, v)
                    p.start()
                    self.addCleanup(p.stop)
        sock = patch.dict(os.environ, ZDWM_SOCKET="")
        sock.start()
        self.addCleanup(sock.stop)

    def test_themes(self):
        for theme in model.THEMES * 2:
            cfg = model.validate({"theme": theme})
            rev = store.apply(cfg)
            self.assertEqual(theme, model.load(self.file)["theme"])
            self.assertTrue(store.consistent(cfg))
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
            self.assertEqual(len(render.palette(cfg)["ansi"]), 16)
            self.assertEqual((self.gen / "wm").read_text().splitlines()[0], "ZDWM2 " + rev)
            self.assertEqual(
                tomllib.loads((self.gen / "alacritty.toml").read_text())["colors"]["primary"][
                    "background"
                ],
                render.palette(cfg)["background"],
            )
            subprocess.run(["bash", "-n", self.gen / "bashrc"], check=True)
        self.assertEqual(len(store.history()), 7)
        target = self.gen.readlink()
        store.apply(cfg)
        self.assertEqual(self.gen.readlink(), target)

    def test_snapshot_and_failed_live_reload(self):
        rev = store.apply({})
        old = self.gen.readlink()
        with patch.object(
            store, "contact", side_effect=[RuntimeError("disconnected"), None]
        ) as contact:
            with self.assertRaises(RuntimeError):
                store.apply({"inner_gap": 15}, rev)
            self.assertEqual(contact.call_count, 2)
        self.assertEqual(rev, store.revision())
        self.assertEqual(old, self.gen.readlink())
        previous = store.backup()
        store.apply({"layout": "Monocle"}, rev)
        self.assertEqual(model.load(previous)["layout"], "Tile")
        with self.assertRaises(ValueError):
            store.apply({}, rev)
        self.file.write_text("theme = [")
        with self.assertRaises(ValueError):
            model.load(self.file)
        store.apply(model.load(previous), repair=True)
        self.assertEqual(store.revision(), rev)

    def test_popup_fonts(self):
        cfg = model.defaults()
        self.assertEqual(cfg["popup_font"], "JetBrains Mono")
        for available, expected in [
            ({"JetBrains Mono", "Fira Code"}, "JetBrains Mono"),
            ({"JetBrainsMono Nerd Font"}, "JetBrainsMono Nerd Font"),
            ({"Fira Code"}, "Fira Code"),
            (set(), "monospace"),
        ]:
            with patch.object(typography, "installed", return_value=available):
                fonts = typography.resolve(cfg)
                self.assertEqual(fonts["families"][0], expected)
                self.assertIn(cfg["arabic_font"], fonts["families"])
                self.assertIn("JetBrainsMono Nerd Font", fonts["families"])
                self.assertEqual(fonts["title"], dict(weight="SemiBold", px=17))
                self.assertEqual(fonts["button"], dict(weight="Medium", px=15))
                self.assertEqual(fonts["body"], dict(weight="Regular", px=15))
                self.assertEqual(fonts["secondary"], dict(weight="Regular", px=13))
        for dpi, size, pixels in [(72, 9, 12), (144, 11, 22), (240, 15, 24)]:
            fonts = typography.resolve(dict(cfg, popup_size=size, dpi=dpi))
            self.assertEqual(fonts["body"]["px"], pixels)

    @patch.object(typography, "installed", return_value={"JetBrains Mono", "Fira Code"})
    def test_popup_preferences_survive_themes(self, _installed):
        store.apply({})
        self.assertFalse(typography.CONTROLS.keys() & tomllib.loads(self.file.read_text()).keys())
        cfg = model.load()
        custom = dict(popup_font="Fira Code", popup_size=12, popup_weight="Medium")
        original = render.render(cfg, "test")
        cfg.update(custom)
        edited = render.render(cfg, "test")
        self.assertEqual(
            {k for k in original if original[k] != edited[k]},
            {"launcher.rasi", "status.json", "dunstrc"},
        )
        for theme in [*model.THEMES, model.THEMES[0]]:
            store.apply(dict(cfg, theme=theme))
            cfg = model.load()
            self.assertEqual({k: cfg[k] for k in custom}, custom)
            fonts = json.loads((self.gen / "status.json").read_text())["typography"]
            self.assertEqual(fonts["families"][0], "Fira Code")
            self.assertEqual(fonts["body"], dict(weight="Medium", px=16))
            for role in typography.ROLES:
                self.assertIn(
                    typography.description(fonts, role), (self.gen / "launcher.rasi").read_text()
                )
            dunst = (self.gen / "dunstrc").read_text()
            self.assertIn("font = Noto Sans 10", dunst)
            self.assertIn("[zdwm-status]\nappname = Emerald", dunst)
            self.assertIn(typography.description(fonts, "body"), dunst)
            self.assertIn(
                'font.normal.family="Fira Code"', typography.terminal_options({"typography": fonts})
            )

    def test_profiles(self):
        cfg = model.validate(
            {
                "startup": [dict(command="true", enabled=True, delay=1)],
                "layout": "Floating",
                "theme": "amethyst-dream",
            }
        )
        store.save_profile("Study", cfg)
        path = store.profile("Study")
        restored = model.imported(path, model.defaults())
        self.assertEqual(restored["theme"], cfg["theme"])
        self.assertFalse(restored["startup"])
        self.assertFalse(model.LOCAL & tomllib.loads(path.read_text()).keys())
        for dangerous in (
            {"editor": "sh"},
            {"startup": []},
            {"custom": [{"key": "Super+z", "command": "false"}]},
            {"unknown": True},
        ):
            path.write_text(tomli_w.dumps(dangerous))
            with self.assertRaises(ValueError):
                model.imported(path, cfg)
        with self.assertRaises(ValueError):
            store.profile("../outside")

    def test_validation(self):
        for raw in [
            {"version": 0},
            {"version": True},
            {"modules": ["bt", "bt"]},
            {"inner_gap": True},
            {"layout": "x"},
            {"accent": "red;"},
            {"wallpaper": "relative.png"},
            {"clock": "%n"},
            {"labels": "1"},
            {"font": "foo\nbar"},
            {"popup_font": "Bad' font"},
            {"popup_size": 16},
            {"popup_weight": "Unknown"},
            {"custom": [dict(key="Super+f", command="echo")]},
            {"startup": [dict(command="picom", enabled=True, delay=0)]},
            {"bindings": {"Control Center": "Ctrl+Alt+F2"}},
            {"bindings": {"Wi-Fi networks": "Super+Shift+n"}},
            {"rules": [dict(match="Bad\n", workspace=1, monitor=0, floating=True)]},
        ]:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    model.validate(raw)
        self.assertEqual(model.validate({"version": 1})["version"], 2)

    def test_symlink_protection(self):
        self.cfg.mkdir(parents=True)
        dest = self.cfg / "other"
        dest.write_text("version = 2")
        self.file.symlink_to(dest)
        with self.assertRaises(ValueError):
            store.apply({"layout": "Floating"})
        self.assertEqual(dest.read_text(), "version = 2")

    def test_bindings(self):
        settings = model.validate({})
        values = {name: key for _, name, key in bindings.entries(settings)}
        self.assertEqual(len(values), len(set(map(bindings.parse, values.values()))))
        self.assertEqual(values["Control Center"], "Super+c")
        self.assertEqual(values["Floating layout"], "Super+f")
        self.assertEqual(values["Satr quick capture"], "Super+Ctrl+n")
        self.assertEqual(values["Notification history"], "Super+Shift+n")
        self.assertEqual(values["Wi-Fi networks"], "Super+n")
        self.assertEqual(bindings.parse(""), (0, 0))

    def test_package_arguments(self):
        for pkg in ["--help", "foo bar", "x;touch test", "-Sy", "a/b"]:
            with self.assertRaises(ValueError):
                system.packages("Install", pkg)
        self.assertEqual(system.packages("Update", "libX11"), ["xbps-install", "-u", "libX11"])

    def test_display_plans(self):
        d = runpy.run_path(str(model.ROOT / "scripts/emerald-displays.py"))
        dev = d["parse"](
            "eDP connected primary 1366x768+0+0 (normal left right)\n   1366x768 60.0*+\nHDMI connected (normal)\n   1920x1080 59.9+"
        )
        plan = d["pair"](dev, "eDP", "HDMI", "Right")
        self.assertEqual(plan["HDMI"][2], 1366)
        args = d["cmd"](dev, plan, "HDMI")
        self.assertIn("--primary", args)
        self.assertIn("1366x0", args)
        with self.assertRaises(RuntimeError):
            d["cmd"](dev, {}, None)

    def test_customized_backend(self):
        c = model.validate(
            dict(
                modules=[],
                labels="1 2 3 4 5 6 7 8 9",
                accent="#aa00CC",
                bar_height=48,
                low=12,
                terminal_size=16,
                terminal_padding=0,
                prompt="Compact",
                fade=True,
                reduced_motion=True,
                blur=True,
                opacity=70,
                quiet=True,
            )
        )
        files = render.render(c, "abcd")
        self.assertIn("fading = false", files["picom.conf"])
        self.assertIn("timeout = 12", files["dunstrc"])
        self.assertIn("PS1=", files["bashrc"])
        self.assertIn("#aa00CC", files["launcher.rasi"])
        self.assertEqual(tomllib.loads(files["alacritty.toml"])["window"]["opacity"], 0.7)
