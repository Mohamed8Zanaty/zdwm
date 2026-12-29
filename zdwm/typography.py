"""Resolve popup fonts once per settings change, outside the status polling path."""

import json
import re
import subprocess
from functools import lru_cache

PRIMARY = "JetBrains Mono"
ALTERNATIVE = "Fira Code"
NERD = "JetBrainsMono Nerd Font"
WEIGHTS = ["Regular", "Medium", "SemiBold", "Bold"]
CONTROLS = dict(popup_font=PRIMARY, popup_size=(11, 9, 15), popup_weight=WEIGHTS)
ROLES = ("title", "button", "body", "secondary")


@lru_cache(maxsize=1)
def installed():
    """Keep the numeric columns aligned and exclude symbol-only families."""
    try:
        names = subprocess.check_output(
            ["fc-list", ":spacing=100:lang=en", "-f", "%{family[0]}\n"], timeout=4, text=True
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    return {name for name in names.splitlines() if re.fullmatch(r"[\w .+-]{1,64}", name)}


def resolve(c):
    available = installed()
    candidates = (c["popup_font"], PRIMARY, NERD, ALTERNATIVE, "DejaVu Sans Mono")
    family = next((f for f in candidates if f in available), "monospace")
    # Keep the selected Latin face first and explicitly cover Arabic and private-use icons.
    families = [family, c["arabic_font"], NERD, "Symbols Nerd Font Mono"]
    size = c["popup_size"]
    rank = WEIGHTS.index(c["popup_weight"])
    # Both Pango and Qt accept pixels. Convert points once, including the chosen X11 DPI.
    # Keep small text readable and leave room for nine rows on laptop displays.
    scale = max(12 / size, min(c["dpi"] / 72, 24 / size))
    fonts = {"families": list(dict.fromkeys(families)), "size": size}
    for role, offset, emphasis in zip(ROLES, (2, 0, 0, -1), (2, 1, 0, 0)):
        fonts[role] = {
            "weight": WEIGHTS[min(rank + emphasis, len(WEIGHTS) - 1)],
            "px": round((size + offset) * scale),
        }
    return fonts


def description(fonts, role):
    face = fonts[role]
    return f"{','.join(fonts['families'])} {face['weight']} {face['px']}px"


def runtime_fonts(settings):
    """Standalone helpers and older renders may not have a typography section."""
    if "typography" in settings:
        return settings["typography"]
    from .model import defaults

    return resolve(defaults())


def terminal_options(settings):
    """Scope overrides to the bar's resource monitor and nmcli credential prompt."""
    fonts = runtime_fonts(settings)
    family = json.dumps(fonts["families"][0], ensure_ascii=False)
    options = [f"font.{style}.family={family}" for style in ("normal", "bold", "italic")]
    options += [f'font.normal.style="{fonts["body"]["weight"]}"', f'font.size={fonts["size"]}.0']
    return [arg for option in options for arg in ("-o", option)]
