"""Small, private GTK tool preferences, independent of document history."""

import re
import tomllib

import tomli_w

from . import model, store

FILE = model.CONFIG / "pdf-tools.toml"
TOOLS = ("Ink", "Highlight", "FreeText", "Underline", "StrikeOut")
NAMES = {
    "#e95757": "Red",
    "#4285ed": "Blue",
    "#21b980": "Green",
    "#ffda45": "Yellow",
    "#64dc8a": "Mint",
    "#ff80b4": "Pink",
    "#21d4dc": "Cyan",
    "#ff9034": "Orange",
    "#a277ff": "Purple",
    "#000000": "Black",
    "#ffffff": "White",
}
PEN = tuple(NAMES)[:3]
HIGHLIGHT = tuple(NAMES)[3:6]


def pins(kind):
    return list(HIGHLIGHT if kind == "Highlight" else PEN)


def valid(color):
    return isinstance(color, str) and bool(re.fullmatch("#[a-fA-F0-9]{6}", color))


def read():
    if not FILE.exists():
        return {}
    model.require(FILE.is_file() and FILE.stat().st_size < 262144, "Invalid PDF preferences")
    return tomllib.loads(FILE.read_text())


class Preferences:
    def __init__(self, config):
        self.changes = {}
        self.values = {"session": {"tool": "Ink"}, "Erase": {"mode": "Partial", "width": 24}}
        for kind in TOOLS:
            marker = kind == "Highlight"
            color = config["highlight_color" if marker else "pen_color"]
            self.values[kind] = dict(
                pins=pins(kind),
                color=color.lower() or pins(kind)[0 if marker else 2],
                width=15 if marker else config["pen_width"] if kind == "Ink" else 3,
                opacity=0.42 if marker else 1.0,
            )
        source = read()
        for kind, values in self.values.items():
            data = source.get(kind, {})
            if not isinstance(data, dict):
                continue
            for key in values:
                v = data.get(key)
                if key == "pins" and isinstance(v, list) and all(map(valid, v)):
                    values[key] = list(dict.fromkeys(c.lower() for c in v))
                if key == "tool" and v in (*TOOLS, "Erase", "Select"):
                    values[key] = v
                if key == "mode" and v in ("Partial", "Object"):
                    values[key] = v
                if key == "opacity" and type(v) in (int, float) and 0.05 <= v <= 1:
                    values[key] = v
                # An explicit change in Control Center replaces the previous
                # drawing default, without resetting any custom palettes.
                if key == "width" and type(v) is int and 1 <= v <= (120 if kind == "Erase" else 64):
                    if (
                        kind != "Ink"
                        or data.get("base_width", config["pen_width"]) == config["pen_width"]
                    ):
                        values[key] = v
                if key == "color" and valid(v):
                    base = config["highlight_color" if kind == "Highlight" else "pen_color"]
                    if data.get("base_color", base) == base:
                        values[key] = v.lower()
        self.config = config

    def set(self, kind, **updates):
        self.values[kind].update(updates)
        if kind == "Ink" and "width" in updates:
            updates["base_width"] = self.config["pen_width"]
        if "color" in updates:
            updates["base_color"] = self.config[
                "highlight_color" if kind == "Highlight" else "pen_color"
            ]
        self.changes.setdefault(kind, {}).update(updates)

    def flush(self):
        if not self.changes:
            return
        # Merge only changed fields, even with several readers open.
        with store.lock("pdf-tools"):
            data = read()
            for kind, changes in self.changes.items():
                data.setdefault(kind, {}).update(changes)
            store.write(FILE, tomli_w.dumps(data))
        self.changes.clear()
