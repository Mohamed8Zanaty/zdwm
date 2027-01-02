"""Focused runtime checks without a desktop, real power actions or a live bus."""

import os
import runpy
import select
import signal
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from zdwm import session


class Runtime(unittest.TestCase):
    def test_child_exit_before_select(self):
        previous = signal.getsignal(signal.SIGCHLD)
        with session.child_events() as fd:
            subprocess.run(["true"], check=True)
            self.assertEqual(select.select([fd], [], [], 1)[0], [fd])
            self.assertIn(signal.SIGCHLD, os.read(fd, 1024))
        self.assertEqual(signal.getsignal(signal.SIGCHLD), previous)

    def test_portal_stays_for_pending_or_unavailable_activation(self):
        try:
            from zdwm import portal
        except ImportError:
            self.skipTest("Gio unavailable")
        server = portal.Backend.__new__(portal.Backend)
        server.bus = Mock()
        server.name = 1
        server.pending = {"request": object()}
        with patch.object(portal.Gio, "bus_unown_name") as release:
            server.retire()
            server.bus.call_sync.assert_not_called()
            server.pending.clear()
            server.bus.call_sync.return_value = portal.V("(as)", ([],))
            server.retire()
            server.bus.call_sync.side_effect = portal.GLib.Error("no bus")
            server.retire()
            release.assert_not_called()

    def test_bar_reuses_detailed_battery_label(self):
        script = Path(__file__).resolve().parents[1] / "scripts/emerald-bar.py"
        with patch.object(sys, "path", sys.path.copy()), patch.object(sys, "dont_write_bytecode"):
            publish = runpy.run_path(str(script))["publish"]
        battery = Mock()
        battery.block.return_value = "0test"
        basic = Mock(return_value="0fallback")
        audio = Mock(state=None)
        audio.events.side_effect = [[], [], [], [], [], StopIteration]
        configs = [{"modules": [], "battery_alerts": i < 5} for i in range(6)]
        with (
            patch.dict(os.environ, ZDWM_SOCKET=""),
            patch.dict(
                publish.__globals__,
                settings=Mock(side_effect=configs),
                basic_battery=basic,
                run=lambda *_: "icons",
                cpu=lambda: (0, 0),
                temp=lambda: 42,
                light=lambda: 50,
                memory=lambda: (3, 16),
                keyboard=lambda: "EN",
            ),
            patch("runpy.run_path", return_value={"Monitor": lambda: battery}),
            patch("subprocess.call", return_value=0),
            self.assertRaises(StopIteration),
        ):
            publish(audio)
        self.assertEqual(battery.block.call_count, 2)
        basic.assert_called_once_with()
