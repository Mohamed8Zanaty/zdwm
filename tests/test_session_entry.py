import hashlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from zdwm import install


class SessionEntry(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.session = root / install.SESSION.name
        self.duplicate = root / install.DUPLICATE.name
        self.cli = root / "other-home/.local/bin/zdwm"
        self.cli.parent.mkdir(parents=True)
        self.cli.touch(mode=0o755)
        self.state = root / "state"
        self.receipt = self.state / "session-entry"
        self.local = root / "user/zdwm.desktop"
        self.enterContext(patch.multiple(
            install, SESSION=self.session, DUPLICATE=self.duplicate, CLI=self.cli,
            STATE=self.state, RECEIPT=self.receipt, LOCAL_SESSION=self.local,
            CURRENT=root / "current",
        ))
        run = subprocess.run

        def simulate(args, **kwargs):
            if args[0] == "desktop-file-validate":
                return run(args, **kwargs)
            self.assertEqual(args[0], "sudo")
            if args[-2] == "unlink":
                args[-1].unlink()
            else:
                self.assertIn("install", args)
                shutil.copyfile(args[-2], args[-1])

        self.enterContext(patch.object(install.sp, "run", side_effect=simulate))

    def test_migrate_and_repeat(self):
        legacy = (
            "[Desktop Entry]\nName=Zanaty DWM\nComment=Emerald Midnight Desktop\n"
            f"Exec={self.cli} session\nType=Application\nDesktopNames=dwm;\n"
        )
        self.session.write_text(legacy)
        old = b"old installer asset"
        self.duplicate.write_bytes(old)
        with patch.object(install, "OLD_SESSION_HASH", hashlib.sha256(old).hexdigest()):
            install.session_entry(False, True)
            self.assertFalse(self.state.exists())
            install.session_entry(False, False)
        self.assertEqual(list(self.session.parent.glob("*.desktop")), [self.session])
        self.assertIn(f"\nExec={self.cli} session\n", self.session.read_text())
        self.assertIn("\nName=zdwm\n", self.session.read_text())
        install.session_entry(False, False)
        (backup,) = self.state.glob("xsessions-*")
        self.assertEqual((backup / self.session.name).read_text(), legacy)
        self.assertEqual((backup / self.duplicate.name).read_bytes(), old)
        self.assertEqual(self.receipt.read_text(), install.sha(self.session))
        install.session_entry(True, False)
        self.assertFalse(self.session.exists())

    def test_new_home_and_receipt_guard(self):
        other = self.session.parent / "another user/.local/bin/zdwm"
        with patch.object(install, "CLI", other):
            install.CLI.parent.mkdir(parents=True)
            install.CLI.touch(mode=0o755)
            install.session_entry(False, False)
            self.assertIn(f'\nExec="{install.CLI}" session\n', self.session.read_text())
            self.receipt.unlink()
            with self.assertRaises(ValueError):
                install.session_entry(True, False)
            self.assertTrue(self.session.exists())

    def test_refuse_unknown_and_symlink(self):
        self.duplicate.write_text("custom launcher")
        with self.assertRaises(ValueError):
            install.session_entry(False, False)
        self.assertFalse(self.session.exists())
        self.duplicate.unlink()
        self.session.symlink_to(self.cli)
        with self.assertRaises(ValueError):
            install.session_entry(False, False)
        self.assertTrue(self.session.is_symlink())

    def test_failed_install_keeps_duplicate_and_backup(self):
        self.duplicate.write_bytes(b"old installer asset")
        with patch.object(install, "OLD_SESSION_HASH", install.sha(self.duplicate)):
            with patch.object(install.sp, "run", return_value=None):
                with self.assertRaises(FileNotFoundError):
                    install.session_entry(False, False)
        (backup,) = self.state.glob("xsessions-*")
        self.assertEqual(self.duplicate.read_bytes(), (backup / self.duplicate.name).read_bytes())
        self.assertFalse(self.receipt.exists())

    def test_retire_only_managed_local_link(self):
        self.local.parent.mkdir()
        self.local.symlink_to(self.cli)
        install.retire_local_session()
        self.assertEqual(self.local.readlink(), self.cli)
        self.local.unlink()
        self.local.symlink_to(install.CURRENT / "assets/zdwm.desktop")
        install.retire_local_session()
        self.assertFalse(self.local.is_symlink())
        self.assertNotIn(self.local, install.LINKS)
