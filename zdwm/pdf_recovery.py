"""Private annotation journals. Each live session holds its own advisory lease."""

import fcntl
import hashlib
import json
import os
import tempfile
import uuid
from contextlib import suppress
from pathlib import Path

from .model import STATE, require
from .pdf_document import Mark, identity


def changes(doc):
    """Express the current edits relative to the last *on-disk* annotation arrays."""
    saved, deleted = doc.saved
    pages = {}
    for n in doc.marks.keys() | saved.keys() | {n for n, _ in doc.removed | deleted}:
        before = saved.get(n, ())
        now = doc.marks.get(n, ())
        remove, add = [], []
        position = 0
        for i in range(len(doc.pdf.pages[n].obj.get("/Annots", []))):
            if (n, i) in deleted:
                if (n, i) not in doc.removed:
                    add.extend(doc.embedded(n, i))
            else:
                if (n, i) in doc.removed:
                    remove.append(position)
                position += 1
        # Preserve untouched saved marks, including their appearance streams.
        pending = list(now)
        for i, mark in enumerate(before, position):
            if mark in pending:
                pending.remove(mark)
            else:
                remove.append(i)
        if remove or pending or add:
            pages[n] = [remove, [vars(m) for m in add + pending]]
    return pages


def restore(doc, data):
    require(tuple(data["version"]) == doc.version == identity(doc.path), "PDF changed externally")
    actions = []
    for page, (remove, add) in data["pages"].items():
        n = int(page)
        require(0 <= n < len(doc.pdf.pages), "Invalid recovery page")
        for i in remove:
            require(i >= 0 and doc.editable(n, i), "Protected annotation")
            actions.append((n, i))
        for entry in add:
            for key in ("points", "rects"):
                entry[key] = tuple(map(tuple, entry[key]))
            entry["pressure"] = tuple(entry.get("pressure", ()))
            actions.append((n, Mark(**entry)))
    for n, mark in actions:
        doc.change(n, mark)


class Journal:
    def __init__(self, path, *, record=None):
        key = hashlib.sha256(os.fsencode(path)).hexdigest()
        self.folder = STATE / "pdf/recovery" / key if record is None else record.parent
        self.path = record or self.folder / (uuid.uuid4().hex + ".json")
        self.lease = None

    def lock(self):
        lease = self.path.with_suffix(".lock").open("a")
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lease.close()
            raise
        os.fchmod(lease.fileno(), 0o600)
        self.lease = lease

    def candidates(self):
        for path in sorted(self.folder.glob("*.json")):
            candidate = Journal(path, record=path)
            try:
                candidate.lock()
            except BlockingIOError:
                continue
            try:
                if path.is_file():
                    yield candidate, json.loads(path.read_bytes())
            finally:
                candidate.unlock()

    def write(self, doc, options):
        if not doc.dirty:
            self.clear()
            return
        if not self.lease:
            self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            require(
                not self.folder.is_symlink() and self.folder.stat().st_uid == os.getuid(),
                "Unsafe recovery folder",
            )
            for folder in (self.folder.parent.parent, self.folder.parent, self.folder):
                require(
                    not folder.is_symlink() and folder.stat().st_uid == os.getuid(),
                    "Unsafe recovery directory",
                )
                folder.chmod(0o700)
            self.lock()
        data = {"version": doc.version, "pages": changes(doc), "options": options}
        with tempfile.NamedTemporaryFile(dir=self.folder, mode="w", delete=False) as temp:
            try:
                json.dump(data, temp, separators=(",", ":"))
                temp.flush()
                os.fsync(temp.fileno())
                os.replace(temp.name, self.path)
            finally:
                Path(temp.name).unlink(missing_ok=True)

    def unlock(self):
        if self.lease:
            self.lease.close()
            self.lease = None

    def clear(self):
        if self.lease:
            self.path.unlink(missing_ok=True)
            self.path.with_suffix(".lock").unlink(missing_ok=True)
            self.unlock()
            with suppress(OSError):
                self.folder.rmdir()
