import gzip
import lzma
import sys
import tarfile
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from zdwm import files, integrations, model, render

try:
    from libarchive.exception import ArchiveError

    from zdwm import archives
except ImportError:
    archives = None


class Desktop(unittest.TestCase):
    def test_uris(self):
        name = Path("/tmp/ملفات and spaces #1")
        self.assertEqual(files.local(name.as_uri()), name)
        self.assertEqual(files.local("file://localhost/tmp"), Path("/tmp"))
        for url in ("file://remote/etc", "https://example.org", "file:///tmp/%00"):
            with self.assertRaises(ValueError):
                files.local(url)

    def test_mime(self):
        text = "[Added Associations]\ninode/directory=old;\n[Default Applications]\napplication/pdf=viewer;\ninode/directory=old;\n[Other]\na=b\n"
        result = integrations.directory_default(text, "zdwm-files.desktop")
        self.assertEqual(result, text.replace("old;\n[Other]", "zdwm-files.desktop;\n[Other]"))
        self.assertEqual(integrations.directory_default(result, "zdwm-files.desktop"), result)

    def test_appearance(self):
        for theme in model.THEMES:
            c = model.validate(
                dict(theme=theme, show_parent=False, confirm_trash=False, preview_width=54)
            )
            outputs = render.render(c, "test")
            p = render.palette(c)
            self.assertIn("cursor " + p["primary"], outputs["kitty.conf"])
            slot = tomllib.loads(outputs["yazi/theme.toml"])["tabs"]["active"]["bg"]
            self.assertIn("color" + slot + " " + p["primary"], outputs["files.conf"])
            self.assertEqual(tomllib.loads(outputs["yazi/yazi.toml"])["mgr"]["ratio"], [0, 46, 54])
            keys = tomllib.loads(outputs["yazi/keymap.toml"])["mgr"]["prepend_keymap"]
            self.assertEqual(len(keys), len({str(k["on"]) for k in keys}))
            self.assertIn(dict(on="<Delete>", run="remove --force", desc="Move to trash"), keys)
            self.assertNotIn("remove --permanently --force", str(keys))

    def test_places(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for folder in ("downloads", "projects", "univercity"):
                (home / folder).mkdir()
            (home / "Projects").symlink_to(home / "projects")
            with (
                patch.object(model, "HOME", home),
                patch.object(model, "CONFIG", home / "zdwm"),
                patch.object(files, "BOOKMARKS", home / "places"),
            ):
                files.save_places([str(home / "downloads")] * 2)
                self.assertEqual(len(files.bookmarks()), 1)
                self.assertEqual(files.places()["Projects"], home / "projects")
                self.assertEqual(files.places()["University"], home / "univercity")
                self.assertFalse((home / "Downloads").exists())


@unittest.skipUnless(archives, "python3-libarchive-c required")
class Archive(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.out = self.root / "out"
        self.out.mkdir()
        self.archive = self.root / "University.zip"
        self.member = "University/NN/محاضرة 02.pdf"
        with zipfile.ZipFile(self.archive, "w") as z:
            z.writestr(self.member, b"chosen")
            z.writestr("University/NN/two.txt", "second")
            z.writestr("University/DSP/two.txt", "other")
            z.writestr("University/Resources/LargeVideo.mp4", b"x" * 2000000)

    def test_one_and_tree(self):
        archives.extract(self.archive, [self.member], self.out)
        self.assertEqual([p.name for p in self.out.iterdir()], [Path(self.member).name])
        archives.extract(self.archive, ["University/NN"], self.out, "Full paths")
        self.assertEqual((self.out / self.member).read_bytes(), b"chosen")
        self.assertFalse((self.out / "University/Resources").exists())
        with self.assertRaises(ValueError):
            archives.extract(self.archive, ["University"], self.out, "Flat")
        with patch.object(archives, "MAX_OUTPUT", 3), self.assertRaises(ValueError):
            archives.extract(self.archive, [self.member], self.out)

    def test_collision_and_cancel(self):
        target = self.out / Path(self.member).name
        target.write_text("keep")
        archives.extract(self.archive, [self.member], self.out)
        self.assertEqual(target.read_text(), "keep")

        def cancel(*args):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            archives.extract(
                self.archive, [self.member], self.out, confirm=lambda _: True, progress=cancel
            )
        self.assertEqual(list(self.out.iterdir()), [target])
        self.assertEqual(target.read_text(), "keep")
        archives.extract(self.archive, [self.member], self.out, confirm=lambda _: True)
        self.assertEqual(target.read_text(), "chosen")

    def test_unsafe(self):
        for unsafe in ("../escape", "/absolute", "C:/escape", "d/../../out"):
            with zipfile.ZipFile(self.archive, "w") as z:
                z.writestr(unsafe, "bad")
            with self.assertRaises(ValueError):
                archives.catalog(self.archive)
        for t in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
            name = self.root / "link.tar"
            with tarfile.open(name, "w") as tfile:
                link = tarfile.TarInfo("link")
                link.type = t
                link.linkname = "../outside"
                tfile.addfile(link)
            with self.assertRaises(ValueError):
                archives.catalog(name)
        self.archive.write_bytes(b"broken archive")
        with self.assertRaises((ValueError, ArchiveError)):
            archives.catalog(self.archive)

    def test_symlink_destination(self):
        (self.out / "University").symlink_to(self.root)
        with self.assertRaises(OSError):
            archives.extract(self.archive, [self.member], self.out, "Full paths")
        self.assertFalse((self.root / "NN").exists())
        dest = self.out / Path(self.member).name
        dest.symlink_to(self.archive)
        with self.assertRaises(ValueError):
            archives.extract(self.archive, [self.member], self.out, confirm=lambda _: True)

    def test_formats(self):
        directory = self.root / "مساحة 2"
        directory.mkdir()
        (directory / "$file [1].txt").write_text("exact")
        for kind in ("zip", "7z", "tar", "tar.gz", "tar.bz2", "tar.xz"):
            dest = self.root / ("new." + kind)
            archives.create([directory], dest, kind, 1)
            target = self.out / kind
            target.mkdir()
            archives.extract(dest, [directory.name], target)
            self.assertEqual((target / directory.name / "$file [1].txt").read_text(), "exact")
        for ext, compress in ((".gz", gzip.compress), (".xz", lzma.compress)):
            name = self.root / ("single" + ext)
            name.write_bytes(compress(b"one"))
            archives.extract(name, ["single"], self.out, confirm=lambda _: True)
            self.assertEqual((self.out / "single").read_text(), "one")

    def test_encryption(self):
        import secrets

        import libarchive

        password = secrets.token_hex(12)
        with libarchive.file_writer(
            str(self.archive), "zip", options="encryption=aes256", passphrase=password
        ) as writer:
            writer.add_file_from_memory("member", 4, b"test")
        with self.assertRaises(ArchiveError):
            archives.extract(self.archive, ["member"], self.out)
        self.assertFalse(list(self.out.iterdir()))
        archives.extract(self.archive, ["member"], self.out, password=password)
        self.assertEqual((self.out / "member").read_bytes(), b"test")

    def test_publish_no_clobber(self):
        path = self.out / "name"
        path.write_text("old")
        with self.assertRaises(FileExistsError):
            archives.publish(self.archive, path)
        self.assertTrue(self.archive.exists())
        self.assertEqual(path.read_text(), "old")

    def test_sequential(self):
        sample = self.root / "sample"
        sample.write_text("value")
        types = {"tgz": "gz", "TAR.GZ": "gz"}
        if sys.version_info >= (3, 14):
            types["tar.zst"] = "zst"
        for suffix, compression in types.items():
            archive = self.root / ("source." + suffix)
            with tarfile.open(archive, "w:" + compression) as writer:
                writer.add(sample, "a/b")
                writer.add(sample, "skip")
            target = self.out / suffix
            target.mkdir()
            archives.extract(archive, ["a/b"], target)
            self.assertEqual([p.name for p in target.iterdir()], ["b"])
            self.assertEqual((target / "b").read_text(), "value")

    def test_many(self):
        with zipfile.ZipFile(self.archive, "w") as z:
            for i in range(3000):
                z.writestr(str(i), "hello")
        archives.extract(self.archive, ["4", "2999"], self.out)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["2999", "4"])
