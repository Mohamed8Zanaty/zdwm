"""One immutable PDF snapshot, reversible annotation edits and validated saves."""

import fcntl
import io
import math
import os
import shutil
import stat
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import cairo
import gi
import pikepdf as pdf

from .model import STATE, require

gi.require_version("Poppler", "0.18")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
gi.require_foreign("cairo")
from gi.repository import Pango, PangoCairo, Poppler  # noqa: E402

TYPES = {"Ink", "Highlight", "Underline", "StrikeOut", "FreeText"}


def identity(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode), "Choose a regular file, without a symbolic link.")
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def check_permissions(doc):
    require(not doc.is_encrypted, "Encrypted PDFs can only be read here.")
    require("/Perms" not in doc.Root, "This document has certified permissions.")
    form = doc.Root.get("/AcroForm")
    if form is not None:
        require(not int(form.get("/SigFlags", 0)), "Signature flags detected. Editing is disabled.")
    for obj in doc.objects:
        if isinstance(obj, pdf.Dictionary):
            require(
                not (
                    "/ByteRange" in obj
                    or obj.get("/Type") in (pdf.Name.Sig, pdf.Name.DocTimeStamp)
                    or obj.get("/FT") == pdf.Name.Sig
                ),
                "Signature or signature field detected. Editing is disabled.",
            )


def bounds(points):
    x, y = zip(*points)
    return min(x), min(y), max(x), max(y)


def corners(rect):
    left, t, r, b = rect
    return [(left, t), (r, t), (left, b), (r, b)]


def page_matrix(page, size):
    """Poppler view coordinates (top left) to PDF user space (bottom left)."""
    x, y, right, top = map(float, page.cropbox)
    mx, my, mr, mt = map(float, page.mediabox)
    x, y, right, top = max(x, mx), max(y, my), min(right, mr), min(top, mt)
    turn = int(page.obj.get("/Rotate", 0)) % 360
    require(turn in (0, 90, 180, 270), "Unsupported page rotation")
    width, height = size
    sx, sy = (
        ((right - x) / width, (top - y) / height)
        if turn in (0, 180)
        else ((right - x) / height, (top - y) / width)
    )
    return {
        0: cairo.Matrix(sx, 0, 0, -sy, x, top),
        90: cairo.Matrix(0, sy, sx, 0, x, y),
        180: cairo.Matrix(-sx, 0, 0, sy, right, y),
        270: cairo.Matrix(0, -sy, -sx, 0, right, top),
    }[turn]


def selection(page, start, end, kind):
    rect = Poppler.Rectangle()
    rect.x1, rect.y1 = start
    rect.x2, rect.y2 = end
    if (page.get_selected_text(Poppler.SelectionStyle.GLYPH, rect) or "").strip():
        region = page.get_selected_region(4, Poppler.SelectionStyle.GLYPH, rect)
        areas = []
        for i in range(region.num_rectangles()):
            r = region.get_rectangle(i)
            areas.append((r.x / 4, r.y / 4, (r.x + r.width) / 4, (r.y + r.height) / 4))
        if areas:
            return areas
    # A scan has no glyphs. Keep the drag as a real highlight quadrilateral.
    if kind == "Highlight":
        left, t, r, b = bounds([start, end])
        return [(left, t, r, max(t + 6, b))] if r - left > 1 else []
    return []


@dataclass(frozen=True)
class Mark:
    kind: str
    color: str
    width: float
    rects: tuple
    points: tuple = ()
    text: str = ""

    @classmethod
    def ink(cls, color, width, points):
        left, t, r, b = bounds(points)
        return cls(
            "Ink", color, width, ((left - width, t - width, r + width, b + width),), tuple(points)
        )

    def hit(self, x, y):
        if self.points:
            for (a, b), (c, d) in zip(self.points, self.points[1:]):
                dx, dy = c - a, d - b
                u = max(0, min(1, ((x - a) * dx + (y - b) * dy) / (dx * dx + dy * dy or 1)))
                if math.hypot(x - a - u * dx, y - b - u * dy) <= self.width / 2 + 4:
                    return True
            return False
        return any(left <= x <= r and t <= y <= b for left, t, r, b in self.rects)

    def draw(self, ctx):
        ctx.save()
        rgb = [v / 255 for v in bytes.fromhex(self.color[1:])]
        ctx.set_source_rgb(*rgb)
        ctx.set_line_width(self.width)
        if self.kind == "Ink":
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
            ctx.set_line_join(cairo.LINE_JOIN_ROUND)
            ctx.move_to(*self.points[0])
            for point in self.points[1:]:
                ctx.line_to(*point)
            ctx.stroke()
        for left, t, r, b in self.rects:
            if self.kind == "Highlight":
                ctx.set_source_rgba(*rgb, 0.42)
                ctx.rectangle(left, t, r - left, b - t)
                ctx.fill()
            elif self.kind in ("Underline", "StrikeOut"):
                y = (t + b) / 2 if self.kind == "StrikeOut" else b - 2
                ctx.move_to(left, y)
                ctx.line_to(r, y)
                ctx.stroke()
            elif self.kind == "FreeText":
                ctx.rectangle(left, t, r - left, b - t)
                ctx.clip()
                ctx.set_source_rgb(1, 1, 1)
                ctx.paint()
                ctx.set_source_rgb(*rgb)
                ctx.rectangle(left, t, 3, b - t)
                ctx.fill()
                ctx.set_source_rgb(*(v * 0.48 for v in rgb))
                ctx.move_to(left + 6, t + 3)
                layout = PangoCairo.create_layout(ctx)
                font = Pango.FontDescription.from_string("Sans")
                font.set_absolute_size(13 * Pango.SCALE)
                layout.set_font_description(font)
                layout.set_text(self.text, -1)
                layout.set_width(int((r - left - 10) * Pango.SCALE))
                layout.set_wrap(Pango.WrapMode.WORD_CHAR)
                PangoCairo.show_layout(ctx, layout)
        ctx.restore()

    def embed(self, doc, matrix):
        def convert(points):
            return [matrix.transform_point(*point) for point in points]

        def flat(points):
            return [v for xy in convert(points) for v in xy]

        quads = [pt for rect in self.rects for pt in corners(rect)]
        left, b, r, t = bounds(convert(quads))
        rgb = [v / 255 for v in bytes.fromhex(self.color[1:])]
        obj = pdf.Dictionary(
            Type=pdf.Name.Annot,
            Subtype=pdf.Name("/" + self.kind),
            Rect=[left, b, r, t],
            F=4,
            C=rgb,
            NM=str(uuid.uuid4()),
        )
        if self.kind == "Ink":
            obj.InkList = [flat(self.points)]
            obj.BS = pdf.Dictionary(W=self.width, S=pdf.Name.S)
        elif self.kind == "FreeText":
            obj.Contents = self.text
            obj.DA = "/Helv 13 Tf 0 g"
        else:
            obj.QuadPoints = flat(quads)
        # Embed a small vector appearance stream, including shaped note glyphs.
        data = io.BytesIO()
        surface = cairo.PDFSurface(data, r - left, t - b)
        ctx = cairo.Context(surface)
        ctx.translate(-left, t)
        ctx.scale(1, -1)
        ctx.transform(matrix)
        self.draw(ctx)
        surface.finish()
        with pdf.open(data) as appearance:
            obj.AP = pdf.Dictionary(N=doc.copy_foreign(appearance.pages[0].as_form_xobject()))
        return doc.make_indirect(obj)


class Document:
    def __init__(self, path):
        self.path = Path(path).resolve(strict=True)
        self.version = identity(self.path)
        self.temp = tempfile.TemporaryDirectory(prefix="zdwm-annotation-")
        self.snapshot = Path(self.temp.name) / "source.pdf"
        try:
            shutil.copyfile(self.path, self.snapshot)
            require(self.version == identity(self.path), "File changed while opening. Try again.")
            self.pdf = pdf.open(self.snapshot, attempt_recovery=False)
            check_permissions(self.pdf)
            self.view = Poppler.Document.new_from_file(self.snapshot.as_uri(), None)
            require(self.view.get_n_pages() == len(self.pdf.pages), "Inconsistent PDF page count")
        except BaseException:
            if hasattr(self, "pdf"):
                self.pdf.close()
            self.temp.cleanup()
            raise
        self.undo = []
        self.redo = []
        self.saved = ()
        self.marks = {}
        self.removed = set()

    def close(self):
        self.pdf.close()
        self.temp.cleanup()

    @property
    def dirty(self):
        return tuple(self.undo) != self.saved

    def change(self, index, mark, erase=False):
        self.redo.clear()
        marks = self.marks.get(index, [])
        position = (
            next(i for i, m in enumerate(marks) if m is mark)
            if erase and not isinstance(mark, int)
            else len(marks)
        )
        self.perform((index, mark, erase, position))

    def perform(self, action, reverse=False):
        index, mark, erase, position = action
        if isinstance(mark, int):
            (self.removed.discard if reverse else self.removed.add)((index, mark))
        else:
            marks = self.marks.setdefault(index, [])
            if erase != reverse:
                marks.pop(position)
            else:
                marks.insert(position, mark)
        (self.redo if reverse else self.undo).append(action)

    def history(self, redo):
        actions = self.redo if redo else self.undo
        if actions:
            action = actions.pop()
            self.perform(action, not redo)
            return action[0]

    def matrix(self, index):
        return page_matrix(self.pdf.pages[index], self.view.get_page(index).get_size())

    def erase(self, index, x, y):
        for mark in reversed(self.marks.get(index, ())):
            if mark.hit(x, y):
                self.change(index, mark, True)
                return True
        matrix = self.matrix(index)
        u, v = matrix.transform_point(x, y)
        annots = self.pdf.pages[index].obj.get("/Annots", [])
        for i in reversed(range(len(annots))):
            a = annots[i]
            if (index, i) in self.removed or str(a.get("/Subtype"))[1:] not in TYPES:
                continue
            if int(a.get("/F", 0)) & (1 | 2 | 32 | 64 | 128 | 512) or "/Popup" in a or "/IRT" in a:
                continue
            if any(other.get("/IRT") == a for other in annots):
                continue
            left, b, r, t = map(float, a.Rect)
            if not (left <= u <= r and b <= v <= t):
                continue
            # The outer rectangle of an ink annotation can span the whole page.
            if a.Subtype == pdf.Name.Ink:
                width = float(a.get("/BS", {}).get("/W", 1))
                strokes = (
                    list(zip(map(float, line[::2]), map(float, line[1::2])))
                    for line in map(list, a.get("/InkList", []))
                )
                if not any(points and Mark.ink("", width, points).hit(u, v) for points in strokes):
                    continue
            self.change(index, i, True)
            return True
        return False

    def base_page(self, index):
        if not any(n == index for n, _ in self.removed):
            return self.view.get_page(index)
        # Render only this page with deleted annotations omitted, even on undo.
        with pdf.new() as tmp:
            tmp.pages.append(self.pdf.pages[index])
            page = tmp.pages[0]
            page.Annots = [a for i, a in enumerate(page.Annots) if (index, i) not in self.removed]
            data = io.BytesIO()
            tmp.save(data)
            from gi.repository import GLib

            return Poppler.Document.new_from_bytes(GLib.Bytes.new(data.getvalue()), None).get_page(
                0
            )

    def serialize(self, path):
        expected = {}
        with pdf.open(self.snapshot, attempt_recovery=False) as doc:
            for n in self.marks.keys() | {n for n, _ in self.removed}:
                page = doc.pages[n]
                annots = [
                    a
                    for i, a in enumerate(page.obj.get("/Annots", []))
                    if (n, i) not in self.removed
                ]
                matrix = self.matrix(n)
                annots.extend(m.embed(doc, matrix) for m in self.marks.get(n, ()))
                page.Annots = annots
                expected[n] = [str(a.Subtype) for a in annots]
            doc.save(path, fix_metadata_version=False)
        with pdf.open(path, attempt_recovery=False) as doc:
            require(len(doc.pages) == len(self.pdf.pages), "Incomplete saved PDF")
            for n, types in expected.items():
                require(
                    [str(a.Subtype) for a in doc.pages[n].Annots] == types,
                    "Annotation validation failed",
                )
            require(not doc.check_pdf_syntax(), "PDF validation failed. Original retained.")

    def save(self, target=None):
        path = self.path if target is None else Path(target).absolute()
        require(not path.is_symlink(), "Choose a file without a symbolic link.")
        path = path.resolve()
        conflict = "The PDF changed externally. Use Save As with a new name."
        # Serialize writers in this directory, including first saves.
        fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            old = identity(path) if path.exists() else None
            if path == self.path:
                require(old == self.version, conflict)
            if old:
                info = path.stat()
                require(
                    info.st_nlink == 1
                    and info.st_uid == os.getuid()
                    and info.st_mode & 0o222
                    and os.access(path, os.W_OK),
                    "Read-only, shared or linked file. Use Save As.",
                )
                if path != self.path:
                    with pdf.open(path, attempt_recovery=False) as other:
                        check_permissions(other)
            with tempfile.TemporaryDirectory(dir=path.parent) as folder:
                stage = Path(folder) / "verified.pdf"
                self.serialize(stage)
                if old:
                    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + str(time.time_ns())
                    backup = STATE / "pdf-backups" / stamp
                    backup.mkdir(parents=True, mode=0o700)
                    with path.open("rb") as src, (backup / "original.pdf").open("xb") as out:
                        shutil.copyfileobj(src, out)
                        out.flush()
                        os.fsync(out.fileno())
                    (backup / "path").write_bytes(os.fsencode(path))
                    os.chown(stage, -1, info.st_gid)
                    stage.chmod(stat.S_IMODE(info.st_mode) & 0o777)
                    # Retain named POSIX access permissions where present.
                    acl = "system.posix_acl_access"
                    if acl in os.listxattr(path):
                        os.setxattr(stage, acl, os.getxattr(path, acl))
                else:
                    stage.chmod(0o600)
                with stage.open("rb") as f:
                    os.fsync(f.fileno())
                if old:
                    require(identity(path) == old, conflict)
                    os.replace(stage, path)
                else:
                    os.link(stage, path)
                os.fsync(fd)
            self.path = path
            self.version = identity(path)
            self.saved = tuple(self.undo)
        finally:
            os.close(fd)
