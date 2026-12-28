import json
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from zdwm import audio, integrations, model, render, session, store


class Volume(unittest.TestCase):
    def test_levels_and_locale(self):
        for value, icon, reading in [
            ("0.15", "󰕿", "15%"),
            ("0,50", "󰖀", "50%"),
            ("0.85", "󰕾", "85%"),
            ("1.24", "󰕾", "124%"),
            ("0.42 [MUTED]", "󰖁", "Muted"),
        ]:
            with patch.object(audio, "run", return_value="Volume: " + value):
                self.assertEqual(audio.label(audio.volume())[1:], f"{icon} {reading}")

    def test_fallback(self):
        raw = "Volume: front-left: 1 / 45% / -3 dB, front-right: 1 / 55% / -4 dB"
        with patch.object(audio, "run", side_effect=[None, raw, "Mute: yes"]):
            self.assertEqual(audio.volume(), (50, True))
        with patch.object(audio, "run", return_value=None):
            self.assertIsNone(audio.volume())
            self.assertNotIn("?", audio.label(None))
            self.assertNotIn("%", audio.label(None))

    def test_dead_core_with_orphan_pulse_process(self):
        s = session.Session({}, False)
        with (
            patch.object(session, "audio_probe", return_value=None),
            patch.object(session, "running", return_value=True),
            patch.object(s, "start") as start,
        ):
            s.audio()
            start.assert_called_once_with("audio", "pipewire", optional=True)


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="desktop test ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.cfg = cfg = self.home / ".config/zdwm"
        for mod in (model, render, store):
            for k, v in dict(
                HOME=self.home,
                CONFIG=cfg,
                FILE=cfg / "config.toml",
                GEN=cfg / "generated",
                STATE=self.home / "state",
                HISTORY=self.home / "history",
            ).items():
                if hasattr(mod, k):
                    self.enterContext(patch.object(mod, k, v))
        self.enterContext(patch.dict(os.environ, ZDWM_SOCKET=""))

    def test_imports_and_rollback(self):
        path = self.cfg.parent / "alacritty.toml"
        path.parent.mkdir()
        path.write_text("""[general]
import = ["user.toml"]
[font]
size = 14
[window]
opacity = 0.79
[colors.primary]
background = "#112233"
[colors]
draw_bold_text_with_bright_colors = true
[terminal.shell]
program = "bash"
""")
        original = path.read_bytes()
        store.apply({})
        installed = tomllib.loads(path.read_text())
        self.assertEqual(installed["font"]["size"], 14)
        self.assertEqual(installed["window"]["opacity"], 0.79)
        self.assertTrue(installed["colors"]["draw_bold_text_with_bright_colors"])
        self.assertNotIn("primary", installed["colors"])
        self.assertEqual(installed["terminal"]["shell"]["program"], "bash")
        base, user, colors = installed["general"]["import"]
        self.assertTrue(Path(base).exists())
        self.assertEqual(user, "user.toml")
        before = Path(colors).read_bytes()
        with patch.object(store, "contact", side_effect=[RuntimeError("failure"), None]):
            with self.assertRaises(RuntimeError):
                store.apply({"theme": "desert-bloom"})
        self.assertEqual(Path(colors).read_bytes(), before)
        for theme in [*model.THEMES, model.THEMES[0]]:
            store.apply({"theme": theme})
            p = render.PALETTES[theme]
            data = tomllib.loads(Path(colors).read_text())["colors"]
            self.assertEqual(
                list(data["normal"].values()) + list(data["bright"].values()), p["ansi"]
            )
            self.assertEqual(data["primary"]["background"], p["background"])
            self.assertEqual(tomllib.loads(path.read_text()), installed)
        store.restore_apps()
        self.assertEqual(path.read_bytes(), original)

    def test_shell_toggle(self):
        import subprocess

        bash = self.home / ".bashrc"
        bash.write_text("""alias keep=true
# Zanaty Fastfetch
if [[ $- == *i* && $SHLVL -eq 1 ]]; then
    fastfetch
fi
""")
        exe = self.home / "fastfetch"
        exe.write_text("#!/bin/sh\necho fetch\n")
        exe.chmod(0o700)
        for enabled in (False, True, True, False):
            store.apply({"fastfetch": enabled})
            self.assertEqual(bash.read_text().count("# zdwm Fastfetch"), 1)
            result = subprocess.run(
                ["bash", "--noprofile", "-ic", "alias keep"],
                text=True,
                env={"HOME": str(self.home), "PATH": str(self.home) + ":/usr/bin", "SHLVL": "0"},
                capture_output=True,
                check=True,
            )
            self.assertEqual(result.stdout.count("fetch"), int(enabled))
            self.assertIn("alias keep=", result.stdout)

    def test_editor_and_prompt(self):
        editor = self.cfg.parent / "VSCodium/User/settings.json"
        editor.parent.mkdir(parents=True)
        editor.write_text("""{"editor.fontSize": 17,
// Zanaty Emerald Theme
"workbench.colorCustomizations": {"editor.background": "#112233"}}""")
        prompt = self.cfg.parent / "starship.toml"
        prompt.write_text('format = "[╭─](#00DFA2) [╰─](#00DFA2)"\n')
        for theme in [*model.THEMES, model.THEMES[0]]:
            store.apply({"theme": theme})
            data = json.loads(editor.read_text().replace("// zdwm Theme", ""))
            self.assertEqual(data["editor.fontSize"], 17)
            self.assertEqual(
                data["workbench.colorCustomizations"]["editor.background"],
                render.PALETTES[theme]["background"],
            )
            self.assertEqual(
                tomllib.loads(prompt.read_text())["palettes"]["zdwm"]["zdwm_primary"],
                render.PALETTES[theme]["primary"],
            )
            self.assertFalse(
                integrations.plan(model.load(), render.render(model.load(), store.revision())).files
            )
