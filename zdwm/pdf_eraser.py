"""Sweep a circular brush in page coordinates. Keep the paths as PDF vectors."""

import math
from dataclasses import replace

from .pdf_document import Change, Mark

EPS = 1e-8


def interval(p, q, a, b, radius):
    """Parameter range of segment pq inside the capsule around ab.

    Intersect the two end disks and the middle strip with the line.
    Their union is convex. A tangent has no interior and cuts nothing.
    """
    x, y = p
    dx, dy = q[0] - x, q[1] - y
    length2 = dx * dx + dy * dy
    if length2 < EPS:
        return None
    lo, hi = 1.0, 0.0
    for cx, cy in (a, b):
        u, v = cx - x, cy - y
        disc = radius * radius * length2 - (dx * v - dy * u) ** 2
        if disc > 0:
            mid = (dx * u + dy * v) / length2
            half = math.sqrt(disc) / length2
            lo, hi = min(lo, mid - half), max(hi, mid + half)
    sx, sy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(sx, sy)
    if length > EPS:
        u, v = x - a[0], y - a[1]
        start, stop = 0.0, 1.0
        for offset, slope, minimum, maximum in (
            (sx * u + sy * v, sx * dx + sy * dy, 0, length * length),
            (sx * v - sy * u, sx * dy - sy * dx, -radius * length, radius * length),
        ):
            if abs(slope) < EPS:
                if offset <= minimum + EPS or offset >= maximum - EPS:
                    break
                continue
            t, s = (minimum - offset) / slope, (maximum - offset) / slope
            start, stop = max(start, min(t, s)), min(stop, max(t, s))
        else:
            if start < stop:
                lo, hi = min(lo, start), max(hi, stop)
    lo, hi = max(lo, 0.0), min(hi, 1.0)
    if hi - lo > EPS:
        return lo, hi


def overlaps(rect, box, pad=0):
    return (
        rect[0] < box[2] + pad
        and rect[2] > box[0] - pad
        and rect[1] < box[3] + pad
        and rect[3] > box[1] - pad
    )


def ink(mark, a, b, radius, whole):
    # Cut far enough back for round end caps. Keep each surviving run intact,
    # including intermediate vertices and the widths of pressure segments.
    fragments = []
    run = []
    force = []
    length = 0
    changed = False

    def append(point, pressure):
        nonlocal length
        if run:
            distance = math.dist(run[-1], point)
            if distance < EPS:
                return
            length += distance
        run.append(point)
        if mark.pressure:
            force.append(pressure)

    def finish():
        nonlocal length
        if length > min(0.35, mark.width * 0.12):
            fragments.append(Mark.ink(mark.color, mark.width, run, mark.opacity, force))
        run.clear()
        force.clear()
        length = 0

    pts = mark.points
    append(pts[0], mark.pressure[0] if mark.pressure else 1)
    for i in range(1, len(pts)):
        p, q = pts[i - 1], pts[i]
        power = mark.pressure[i] if mark.pressure else 1
        cut = interval(p, q, a, b, radius + mark.width * power / 2)
        if not cut:
            if not run:
                append(p, power)
            append(q, power)
            continue
        if whole:
            return []
        changed = True
        lo, hi = cut
        dx, dy = q[0] - p[0], q[1] - p[1]
        if lo > EPS:
            if not run:
                append(p, power)
            append((p[0] + dx * lo, p[1] + dy * lo), power)
        finish()
        if hi < 1 - EPS:
            append((p[0] + dx * hi, p[1] + dy * hi), power)
            append(q, power)
    if changed:
        finish()
        return fragments


def band(rect, a, b, radius):
    """Project the capsule clipped to a horizontal text band onto its x axis."""
    left, top, right, bottom = rect
    spans = []
    for x, y in (a, b):
        offset = max(top - y, y - bottom, 0)
        if offset < radius:
            d = math.sqrt(radius**2 - offset**2)
            spans.append((x - d, x + d))
    for y in (top, bottom):
        hit = interval((left, y), (right, y), a, b, radius)
        if hit:
            spans.append(tuple(left + t * (right - left) for t in hit))
    if spans:
        start = max(left, min(x for x, _ in spans))
        end = min(right, max(x for _, x in spans))
        if end - start > EPS:
            return start, end


def cut_mark(mark, a, b, radius, box, whole):
    """None means unchanged. An empty list means completely erased."""
    if mark.points:
        if overlaps(mark.rects[0], box):
            return ink(mark, a, b, radius, whole)
        return None
    if mark.kind == "FreeText" and not whole:
        return None
    changed = False
    rects = []
    for rect in mark.rects:
        lft, top, right, bot = rect
        if not overlaps(rect, box, mark.width / 2):
            rects.append(rect)
            continue
        if mark.kind in ("Underline", "StrikeOut"):
            y = bot - 2 if mark.kind == "Underline" else (top + bot) / 2
            hit = interval((lft, y), (right, y), a, b, radius + mark.width / 2)
            span = hit and tuple(lft + t * (right - lft) for t in hit)
        else:
            span = band(rect, a, b, radius)
        if not span:
            rects.append(rect)
            continue
        if whole:
            return []
        changed = True
        # Keep text markup as page-aligned QuadPoints. On a tall scan region
        # keep the material above and below the sweep as well.
        if mark.kind == "Highlight" and bot - top > 28:
            if top < box[1]:
                rects.append((lft, top, right, box[1]))
                top = box[1]
            if bot > box[3]:
                rects.append((lft, box[3], right, bot))
                bot = box[3]
        if span[0] - lft > 0.05:
            rects.append((lft, top, span[0], bot))
        if right - span[1] > 0.05:
            rects.append((span[1], top, right, bot))
    if changed:
        return [replace(mark, rects=tuple(rects))] if rects else []


class Eraser:
    """Live page edits, compressed to one sparse change set on release."""

    def __init__(self, doc, whole=False):
        self.doc = doc
        self.whole = whole
        self.previous = None
        self.original = {}
        self.hidden = {}
        self.imported = {}

    def sweep(self, n, point, radius):
        prev = self.previous
        self.previous = n, point
        a = prev[1] if prev and prev[0] == n else point
        b = point
        box = (
            min(a[0], b[0]) - radius,
            min(a[1], b[1]) - radius,
            max(a[0], b[0]) + radius,
            max(a[1], b[1]) + radius,
        )
        marks = self.doc.marks.get(n, [])
        edits = []
        for i, mark in enumerate(marks):
            parts = cut_mark(mark, a, b, radius, box, self.whole)
            if parts is not None:
                edits.append((i, parts))
        if n not in self.imported:
            self.imported[n] = self.doc.erasable(n)
        newly_hidden = []
        for i, group in self.imported[n].items():
            if (n, i) in self.doc.removed:
                continue
            survivors = []
            touched = False
            for mark in group:
                parts = cut_mark(mark, a, b, radius, box, self.whole)
                if parts is None:
                    survivors.append(mark)
                else:
                    touched = True
                    survivors.extend(parts)
            if touched:
                newly_hidden.append((i, survivors))
        if not edits and not newly_hidden:
            return False
        if n not in self.original:
            self.original[n] = tuple(marks)
            self.hidden[n] = []
        self.doc.marks[n] = marks
        for i, parts in reversed(edits):
            marks[i : i + 1] = parts
        for i, parts in newly_hidden:
            self.doc.removed.add((n, i))
            self.hidden[n].append(i)
            marks.extend(parts)
        return True

    def finish(self, cancel=False):
        if not self.original:
            return ()
        changes = []
        for n, old in self.original.items():
            new = self.doc.marks[n]
            before = {id(m) for m in old}
            after = {id(m) for m in new}
            changes.append(
                Change(
                    n,
                    tuple((i, m) for i, m in enumerate(old) if id(m) not in after),
                    tuple((i, m) for i, m in enumerate(new) if id(m) not in before),
                    tuple(self.hidden[n]),
                )
            )
        if cancel:
            self.doc.apply(changes, reverse=True)
        else:
            self.doc.record(changes)
        return tuple(self.original)
