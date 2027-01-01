"""Generated documents only. All backup paths stay inside the test directory."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from zdwm import model, pdf_config, render

PDF_DEPS = all(importlib.util.find_spec(m) for m in ("gi", "pikepdf", "cairo"))
if PDF_DEPS:
    import cairo
    import pikepdf as pdf

    from zdwm.pdf_document import Document, Mark, Pango, PangoCairo, selection


def fixture(path, count=6):
    surface = cairo.PDFSurface(str(path), 600, 740)
    ctx = cairo.Context(surface)
    surface.set_metadata(cairo.PDF_METADATA_TITLE, "Field notebook")
    for n in range(count):
        surface.set_size(600, 740 if n != 3 else 480)
        if n < 4:
            surface.add_outline(cairo.PDF_OUTLINE_ROOT, f"Section {n + 1}", f"page={n + 1}", 0)
        if n == 2:
            im = cairo.ImageSurface(cairo.FORMAT_RGB24, 600, 740)
            scan = cairo.Context(im)
            scan.set_source_rgb(0.93, 0.95, 0.97)
            scan.paint()
            scan.set_source_rgb(0.1, 0.2, 0.4)
            scan.set_font_size(24)
            scan.move_to(60, 95)
            scan.show_text("Scanned page")
            for y in range(220, 700, 80):
                scan.move_to(70, y)
                scan.show_text(f"Survey point  /  {y}")
            ctx.set_source_surface(im)
            ctx.paint()
        else:
            ctx.set_source_rgb(0.04, 0.16, 0.14)
            ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            ctx.set_font_size(25)
            ctx.move_to(48, 70)
            ctx.show_text(f"Field notes   /   {n + 1:02d}")
            ctx.set_font_size(13)
            ctx.select_font_face("Sans")
            for i, text in enumerate(
                (
                    "Follow the river past the old bridge.",
                    "Look for the green trail markers.",
                    "Record the distance at each crossing.",
                )
            ):
                ctx.move_to(48, 116 + i * 27)
                ctx.show_text(text)
            layout = PangoCairo.create_layout(ctx)
            layout.set_font_description(Pango.FontDescription("Noto Sans Arabic 11"))
            layout.set_text("مسار النهر", -1)
            ctx.move_to(430, 44)
            PangoCairo.show_layout(ctx, layout)
            ctx.tag_begin(cairo.TAG_LINK, "page=3")
            ctx.move_to(48, 210)
            ctx.set_source_rgb(0.02, 0.38, 0.45)
            ctx.show_text("View the map   →")
            ctx.tag_end(cairo.TAG_LINK)
            im = cairo.ImageSurface(cairo.FORMAT_RGB24, 46, 26)
            tile = cairo.Context(im)
            tile.set_source_rgb(0.15, 0.53, 0.68)
            tile.paint()
            tile.set_source_rgb(0.08, 0.38, 0.3)
            tile.move_to(0, 18)
            tile.line_to(20, 6)
            tile.line_to(46, 22)
            tile.line_to(46, 26)
            tile.line_to(0, 26)
            tile.fill()
            ctx.set_source_surface(im, 492, 188)
            ctx.paint()
            ctx.set_source_rgb(0.02, 0.38, 0.45)
            ctx.set_line_width(1.6)
            ctx.move_to(48, 87)
            ctx.line_to(540, 87)
            ctx.stroke()
        ctx.show_page()
    surface.finish()
    with pdf.open(path, allow_overwriting_input=True) as doc:
        doc.pages[0].Annots.append(
            doc.make_indirect(
                pdf.Dictionary(
                    Type=pdf.Name.Annot,
                    Subtype=pdf.Name.Text,
                    Rect=[100, 260, 120, 280],
                    Contents="Existing comment",
                )
            )
        )
        for i, angle in enumerate((90, 180, 270), 3):
            doc.pages[i].Rotate = angle
            doc.pages[i].CropBox = [20, 30, 580, 450]
        doc.save(path)


class Config(unittest.TestCase):
    def test_palettes_and_shortcuts(self):
        for theme in model.THEMES:
            c = model.validate(dict(theme=theme))
            rc = render.render(c, "revision")["zathurarc"]
            self.assertIn(render.palette(c)["surface"], rc)
            self.assertIn("set recolor false\n", rc)
            self.assertNotIn("zdwm-pdf-annotate", rc)
            self.assertNotIn("$FILE", rc)
        with self.assertRaises(ValueError):
            model.validate(dict(pen_width=0))
        with self.assertRaises(ValueError):
            model.validate(dict(highlight_color="#fff\nexec test"))

    def test_handlers_and_overrides(self):
        before = (
            "[Default Applications]\ntext/plain=editor.desktop;\napplication/pdf=other.desktop;\n"
        )
        after = pdf_config.associations(before, pdf_config.ENTRY)
        self.assertEqual(pdf_config.associations(after, pdf_config.ENTRY), after)
        self.assertEqual(pdf_config.associations(before, None), before)
        self.assertIn("text/plain=editor.desktop;", after)
        self.assertIn("application/pdf=zdwm-zathura.desktop;other.desktop;", after)
        rc = "map a quit\n"
        self.assertEqual(
            pdf_config.configure(pdf_config.configure(rc)), pdf_config.INCLUDE + "\n" + rc
        )

    def test_backend_selection(self):
        with (
            patch("shutil.which", return_value=None),
            patch("subprocess.call", side_effect=[1, 1, 1, 0]),
        ):
            self.assertEqual(pdf_config.backend_packages(), {"zathura-pdf-poppler"})
        with patch("shutil.which", return_value=None), patch("subprocess.call", return_value=1):
            with self.assertRaisesRegex(ValueError, "No Zathura"):
                pdf_config.backend_packages()


@unittest.skipUnless(PDF_DEPS, "Requires Void PDF packages")
class Annotation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch("zdwm.pdf_document.STATE", self.root))
        self.path = self.root / "- ملف 'draft' (α) \"sample\".pdf"
        fixture(self.path)
        self.path.chmod(0o640)
        self.original = self.path.read_bytes()
        self.doc = self.open()
        self.stroke = Mark.ink("#FF1100", 4, [(60, 62), (80, 82), (110, 60)])

    def open(self):
        doc = Document(self.path)
        self.addCleanup(doc.close)
        return doc

    def test_marks_and_preservation(self):
        d = self.doc
        p = d.view.get_page(1)
        for kind in ("Highlight", "Underline", "StrikeOut"):
            areas = selection(p, (50, 110), (185, 117), kind)
            self.assertTrue(areas)
            d.change(1, Mark(kind, "#F8C574", 1, tuple(areas)))
        d.change(1, self.stroke)
        d.change(1, Mark("FreeText", "#217258", 1, ((20, 230, 290, 270),), text="Check  نص"))
        self.assertTrue(d.erase(1, 90, 75))
        d.history(False)
        d.history(True)
        d.history(False)
        d.save()
        self.assertFalse(d.dirty)
        d.history(False)
        self.assertTrue(d.dirty)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        self.assertEqual(
            next(self.root.glob("pdf-backups/*/original.pdf")).read_bytes(), self.original
        )
        other = self.open()
        self.assertEqual(len(other.pdf.pages), 6)
        self.assertEqual(other.pdf.docinfo.Title, "Field notebook")
        self.assertEqual(str(other.pdf.pages[0].Annots[-1].Contents), "Existing comment")
        self.assertEqual(
            [str(a.Subtype) for a in other.pdf.pages[1].Annots],
            ["/Link", "/Highlight", "/Underline", "/StrikeOut", "/Ink", "/FreeText"],
        )
        self.assertTrue(other.pdf.pages[1].get_images())
        self.assertIn("Follow the river", other.view.get_page(1).get_text())
        self.assertEqual(other.pdf.Root.Outlines.Count, d.pdf.Root.Outlines.Count)
        self.assertFalse(other.erase(1, 108, 83))
        self.assertTrue(other.erase(1, 90, 75))
        other.save()
        self.assertNotIn("/Ink", [str(a.Subtype) for a in self.open().pdf.pages[1].Annots])

    def test_scan_rotation_crop_and_placement(self):
        d = self.doc
        p = d.view.get_page(2)
        self.assertFalse(p.get_text())
        areas = selection(p, (60, 60), (120, 78), "Highlight")
        self.assertEqual(areas, [(60, 60, 120, 78)])
        d.change(2, Mark("Highlight", "#F8C574", 1, tuple(areas)))
        for n in (3, 4, 5):
            d.change(n, self.stroke)
        d.save()
        other = self.open()
        for n in (3, 4, 5):
            page = other.view.get_page(n)
            surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 600, 600)
            page.render(cairo.Context(surface))
            blue, green, red = surface.get_data()[
                80 * surface.get_stride() + 78 * 4 : 80 * surface.get_stride() + 78 * 4 + 3
            ]
            self.assertGreater(red, max(green, blue) + 100)
            self.assertEqual(other.pdf.pages[n].CropBox, d.pdf.pages[n].CropBox)
            self.assertEqual(other.pdf.pages[n].Rotate, d.pdf.pages[n].Rotate)

    def test_conflict_readonly_and_failed_save(self):
        d = self.doc
        d.change(0, self.stroke)
        with patch("os.replace", side_effect=OSError("failed")):
            with self.assertRaises(OSError):
                d.save()
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertTrue(d.dirty)
        second = self.open()
        second.change(1, self.stroke)
        second.save()
        with self.assertRaisesRegex(ValueError, "changed externally"):
            d.save()
        self.path.chmod(0o444)
        ro = self.open()
        ro.change(0, self.stroke)
        with self.assertRaisesRegex(ValueError, "Read-only"):
            ro.save()
        copy = self.root / "new.pdf"
        ro.save(copy)
        self.assertTrue(copy.is_file())
        link = self.root / "link.pdf"
        link.symlink_to(copy)
        with self.assertRaises(ValueError):
            ro.save(link)

    def test_signature_field(self):
        with pdf.open(self.path, allow_overwriting_input=True) as source:
            field = source.make_indirect(pdf.Dictionary(FT=pdf.Name.Sig, T="Signature"))
            source.Root.AcroForm = pdf.Dictionary(Fields=[field])
            source.save(self.path)
        with self.assertRaisesRegex(ValueError, "Signature"):
            self.open()

    def test_two_highlight_colors(self):
        for y, color in [(100, "#ffa200"), (180, "#0099ff")]:
            self.doc.change(2, Mark("Highlight", color, 1, ((40, y, 170, y + 14),)))
        self.doc.save()
        a, b = self.open().pdf.pages[2].Annots
        self.assertNotEqual(list(a.C), list(b.C))
        self.assertEqual(len(a.QuadPoints), 8)

    def test_restricted(self):
        with pdf.open(self.path, allow_overwriting_input=True) as doc:
            doc.Root.Perms = pdf.Dictionary()
            doc.save(self.path)
        with self.assertRaisesRegex(ValueError, "certified"):
            self.open()
        self.doc.pdf.save(self.path, encryption=pdf.Encryption(owner="test", user=""))
        with self.assertRaisesRegex(ValueError, "Encrypted"):
            self.open()

    def test_saved_boundary_and_properties(self):
        from dataclasses import replace

        d = self.doc
        d.change(0, self.stroke)
        first = replace(self.stroke, color="#aabbcc", opacity=0.62)
        d.replace(0, self.stroke, first)
        d.save()
        d.history(False)
        self.assertTrue(d.dirty)
        self.assertEqual(d.marks[0], [self.stroke])
        d.history(True)
        self.assertFalse(d.dirty)
        d.replace(0, first, None)
        self.assertTrue(d.dirty)
        d.history(False)
        self.assertFalse(d.dirty)
        d.save()
        other = self.open()
        self.assertEqual(len(other.pdf.pages[0].Annots), 3)
        self.assertEqual(other.find(0, 90, 75)[1].color, "#aabbcc")
        self.assertAlmostEqual(other.find(0, 90, 75)[1].opacity, 0.62)

    def test_private_journal_and_conflicting_sessions(self):
        from zdwm import pdf_recovery as recovery

        self.enterContext(patch.object(recovery, "STATE", self.root))
        d = self.doc
        d.change(0, self.stroke)
        first, second = recovery.Journal(self.path), recovery.Journal(self.path)
        self.addCleanup(first.clear)
        self.addCleanup(second.clear)
        first.write(d, {})
        second.write(d, {})
        self.assertEqual(first.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(first.folder.stat().st_mode & 0o777, 0o700)
        self.assertNotEqual(first.path, second.path)
        self.assertEqual(list(second.candidates()), [])
        first.unlock()
        for candidate, data in second.candidates():
            restored = self.open()
            recovery.restore(restored, data)
            self.assertEqual(d.marks, restored.marks)
            self.assertTrue(restored.dirty)
            self.path.touch()
            with self.assertRaisesRegex(ValueError, "changed externally"):
                recovery.restore(restored, data)
            candidate.clear()
        self.assertFalse(first.path.exists())
        self.assertTrue(second.path.exists())

    def test_journal_after_save_and_undo(self):
        from zdwm.pdf_recovery import changes, restore

        d = self.doc
        d.change(1, self.stroke)
        d.save()
        d.history(False)
        d.change(3, self.stroke)
        reopened = self.open()
        restore(reopened, dict(version=d.version, pages=changes(d)))
        self.assertTrue(reopened.dirty)
        self.assertEqual(reopened.removed, {(1, 1)})
        self.assertEqual(reopened.marks[3], [self.stroke])
        reopened.save()
        again = self.open()
        self.assertEqual(len(again.pdf.pages[1].Annots), 1)
        self.assertEqual(str(again.pdf.pages[3].Annots[-1].Subtype), "/Ink")

    def test_failed_journal_update_retains_last_version(self):
        from zdwm import pdf_recovery as recovery

        self.enterContext(patch.object(recovery, "STATE", self.root))
        j = recovery.Journal(self.path)
        self.addCleanup(j.clear)
        self.doc.change(0, self.stroke)
        j.write(self.doc, {})
        previous = j.path.read_bytes()
        self.doc.change(2, self.stroke)
        with patch("os.replace", side_effect=OSError("No space left on device")):
            with self.assertRaises(OSError):
                j.write(self.doc, {})
        self.assertEqual(previous, j.path.read_bytes())
        self.assertTrue(self.doc.dirty)
        self.assertEqual(self.original, self.path.read_bytes())

    def test_missing_or_tampered_source(self):
        from zdwm import pdf_build

        with patch.dict("os.environ", {"ZDWM_ZATHURA_SOURCE": str(self.path)}):
            with self.assertRaisesRegex(ValueError, "checksum"):
                pdf_build.archive()
        with (
            patch("shutil.which", return_value=None),
            patch.object(pdf_build, "reusable", return_value=False),
        ):
            self.assertIn("meson", pdf_build.dependencies())
            self.assertIn("python3-devel", pdf_build.dependencies())

    def test_swept_cut_grouped_undo_and_recovery(self):
        from zdwm.pdf_eraser import Eraser
        from zdwm.pdf_recovery import changes, restore

        d = self.doc
        for page in (0, 3):
            for y in (60, 120, 180):
                d.change(page, Mark.ink("#12ab34", 4, [(10, y), (210, y)], 0.63, [0.3, 0.5]))
        d.save()
        size = len(d.undo)
        gesture = Eraser(d)
        for page in (0, 3):
            gesture.sweep(page, (110, 10), 8)
            gesture.sweep(page, (110, 220), 8)
        self.assertEqual(gesture.finish(), (0, 3))
        self.assertEqual(len(d.undo), size + 1)
        for page in (0, 3):
            self.assertEqual(len(d.marks[page]), 6)
            a, b = d.marks[page][:2]
            self.assertEqual(a.points[-1], (101, 60))
            self.assertAlmostEqual(b.points[0][0], 119)
            self.assertEqual(b.points[0][1], 60)
            self.assertEqual(
                (b.color, b.width, b.opacity, b.pressure), ("#12ab34", 4, 0.63, (0.5, 0.5))
            )
        d.history(False)
        self.assertFalse(d.dirty)
        d.history(True)
        self.assertTrue(d.dirty)
        data = dict(version=d.version, pages=changes(d))
        restored = self.open()
        restore(restored, data)
        self.assertEqual(restored.marks, d.marks)
        restored.save()
        saved = self.open()
        self.assertEqual(saved.embedded(0, 2)[0].pressure, (0.3, 0.5))
        second = Eraser(saved)
        second.sweep(0, (48, 60), 6)
        second.finish()
        self.assertEqual(len(saved.marks[0]), 2)
        saved.history(False)
        self.assertFalse(saved.dirty)
        saved.history(True)
        saved.save()
        self.assertEqual(len(self.open().pdf.pages[0].Annots), 9)

    def test_no_hit_cancel_and_tangent(self):
        from zdwm.pdf_eraser import Eraser, interval

        d = self.doc
        d.change(0, self.stroke)
        d.save()
        size = len(d.undo)
        eraser = Eraser(d)
        self.assertFalse(eraser.sweep(0, (380, 550), 8))
        self.assertFalse(eraser.finish())
        self.assertEqual(len(d.undo), size)
        self.assertFalse(d.dirty)
        self.assertIsNone(interval((0, 0), (100, 0), (35, 5), (80, 5), 5))
        lo, hi = interval((0, 0), (100, 0), (35, 0), (80, 0), 5)
        self.assertAlmostEqual(lo, 0.3)
        self.assertAlmostEqual(hi, 0.85)
        self.assertTrue(eraser.sweep(0, (80, 82), 4))
        eraser.finish(cancel=True)
        self.assertFalse(d.dirty)
        self.assertEqual(len(d.undo), size)

    def test_partial_markup_and_note_protection(self):
        from zdwm.pdf_eraser import Eraser

        d = self.doc
        for kind in ("Highlight", "Underline", "StrikeOut", "FreeText"):
            d.change(
                1, Mark(kind, "#98a456", 2, ((10, 10, 200, 24), (15, 30, 190, 40)), text="Keep")
            )
        e = Eraser(d)
        e.sweep(1, (85, 5), 4)
        e.sweep(1, (85, 24), 4)
        e.finish()
        for m in d.marks[1][:3]:
            self.assertEqual(len(m.rects), 3)
            self.assertFalse(m.hit(85, 17))
            self.assertTrue(m.hit(85, 35))
        self.assertTrue(d.marks[1][-1].hit(85, 17))
        d.save()
        with pdf.open(self.path) as after:
            for a in list(after.pages[1].Annots)[1:4]:
                self.assertEqual(len(a.QuadPoints), 24)
        e = Eraser(d, whole=True)
        e.sweep(1, (48, 15), 5)
        e.sweep(1, (48, 24), 5)
        e.finish()
        self.assertFalse(d.marks[1])
        d.history(False)
        self.assertFalse(d.dirty)

    def test_order_after_repeated_cuts_and_redo_branch(self):
        from zdwm.pdf_eraser import Eraser

        d = self.doc
        for y in (20, 60, 90):
            d.change(0, Mark.ink("#3890af", 2, [(10, y), (190, y)]))
        original = d.current()
        gesture = Eraser(d)
        for pt in ((45, 50), (45, 100), (125, 100), (125, 50)):
            gesture.sweep(0, pt, 4)
        gesture.finish()
        self.assertEqual(len(d.marks[0]), 7)
        cut = d.current()
        d.history(False)
        self.assertEqual(original, d.current())
        d.history(True)
        self.assertEqual(cut, d.current())
        d.history(False)
        miss = Eraser(d)
        miss.sweep(0, (500, 600), 5)
        miss.finish()
        self.assertTrue(d.redo)
        d.change(1, self.stroke)
        self.assertFalse(d.redo)


class BrushPreferences(unittest.TestCase):
    def test_tool_isolation_and_merge(self):
        from zdwm import pdf_preferences as prefs

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pdf-tools.toml"
            self.enterContext(patch.object(prefs, "FILE", path))
            self.enterContext(patch.object(prefs.store, "STATE", Path(tmp)))
            c = model.defaults()
            a, b = prefs.Preferences(c), prefs.Preferences(c)
            self.assertFalse(path.exists())
            self.assertEqual(a.values["Ink"]["pins"], list(prefs.PEN))
            self.assertEqual(a.values["Highlight"]["pins"], list(prefs.HIGHLIGHT))
            a.set("Ink", width=2, color="#123456", pins=["#123456", "#ffffff"])
            a.set("Erase", width=42, mode="Object")
            b.set("Highlight", width=16, opacity=0.56)
            b.set("session", tool="Underline")
            a.flush()
            b.flush()
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            values = prefs.Preferences(c).values
            self.assertEqual(values["Ink"]["width"], 2)
            self.assertEqual(values["Ink"]["color"], "#123456")
            self.assertEqual(values["Erase"]["mode"], "Object")
            self.assertEqual(values["Highlight"]["opacity"], 0.56)
            self.assertEqual(values["session"]["tool"], "Underline")
            changed = prefs.Preferences(dict(c, pen_width=7)).values
            self.assertEqual(changed["Ink"]["width"], 7)
            self.assertEqual(changed["Ink"]["pins"], values["Ink"]["pins"])
