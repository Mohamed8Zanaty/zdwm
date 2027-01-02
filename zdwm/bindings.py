"""One list for the C action table, X grabs, conflict checks and shortcut viewer."""

import ctypes
import re
from functools import lru_cache

# key, description, program (argv) or built-in C function and its fixed argument
GROUPS = {
    "Applications": [
        ("Super+c", "Control Center", "zdwm settings"),
        ("Super+Return", "Terminal", "zdwm launch terminal"),
        ("Super+d", "Application launcher", "zdwm launch menu"),
        ("Super+r", "Run command", "zdwm launch run"),
        ("Super+e", "File manager", "zdwm launch files"),
        ("Super+w", "Web browser", "zdwm launch browser"),
        ("Super+v", "Text editor", "zdwm launch editor"),
        ("Super+Ctrl+n", "Satr quick capture", "satrlaunch", ".v=satrquick"),
        ("Super+Alt+n", "Satr notebook", "satrlaunch", ".v=satrgui"),
    ],
    "Desktop": [
        ("Super+p", "Displays", "emerald-displays.py"),
        ("Super+Shift+w", "Wallpaper picker", "emerald-wallpaper.py"),
        ("Super+F1", "Keyboard shortcuts", "zdwm shortcuts"),
        ("Super+Shift+n", "Notification history", "emerald-notifications.py"),
        ("Super+a", "Quick settings", "emerald-quick.py"),
        ("Super+Shift+b", "Bluetooth", "emerald-bluetooth.py"),
        ("Super+n", "Wi-Fi networks", "emerald-network.py"),
        ("Super+Shift+v", "Clipboard history", "clipboard.sh"),
        ("Super+x", "Power menu", "power.sh"),
        ("Super+Shift+l", "Lock screen", "power.sh lock"),
        ("Super+Shift+q", "Confirm logout", "power.sh logout"),
        ("Print", "Screenshot region", "flameshot gui"),
        ("Shift+Print", "Full screenshot", "zdwm launch capture"),
        ("Super+Shift+s", "Screenshot selection", "flameshot gui"),
        ("Super+b", "Toggle bar", "togglebar", "0"),
    ],
    "Media": [
        ("XF86AudioRaiseVolume", "Raise volume", "media.sh vol-up"),
        ("XF86AudioLowerVolume", "Lower volume", "media.sh vol-down"),
        ("XF86AudioMute", "Mute speakers", "media.sh mute"),
        ("XF86AudioMicMute", "Mute microphone", "media.sh mic"),
        ("XF86MonBrightnessUp", "Raise brightness", "media.sh bright-up"),
        ("XF86MonBrightnessDown", "Lower brightness", "media.sh bright-down"),
        ("XF86AudioPlay", "Play or pause", "playerctl play-pause"),
        ("XF86AudioNext", "Next track", "playerctl next"),
        ("XF86AudioPrev", "Previous track", "playerctl previous"),
    ],
    "Windows": [
        ("Alt+Tab", "Window switcher", "emeraldswitch", "0"),
        ("Super+s", "Scratchpad", "emeraldtoggle", "0"),
        ("Super+j", "Focus next", "focusstack", ".i=1"),
        ("Super+k", "Focus previous", "focusstack", ".i=-1"),
        ("Super+i", "More masters", "incnmaster", ".i=1"),
        ("Super+o", "Fewer masters", "incnmaster", ".i=-1"),
        ("Super+h", "Shrink master area", "setmfact", ".f=-0.05"),
        ("Super+l", "Expand master area", "setmfact", ".f=0.05"),
        ("Super+Shift+Return", "Promote to master", "zoom", "0"),
        ("Super+q", "Close window", "killclient", "0"),
        ("Super+t", "Tile", "setlayout", ".v=&layouts[0]"),
        ("Super+f", "Floating layout", "setlayout", ".v=&layouts[1]"),
        ("Super+m", "Monocle", "setlayout", ".v=&layouts[2]"),
        ("Super+space", "Previous layout", "setlayout", "0"),
        ("Super+Shift+space", "Toggle floating", "togglefloating", "0"),
        ("Super+Ctrl+f", "Toggle fullscreen", "togglefull", "0"),
        ("Super+comma", "Previous monitor", "focusmon", ".i=-1"),
        ("Super+period", "Next monitor", "focusmon", ".i=1"),
        ("Super+Shift+comma", "Send to previous monitor", "tagmon", ".i=-1"),
        ("Super+Shift+period", "Send to next monitor", "tagmon", ".i=1"),
    ],
    "Workspaces": [
        ("Super+Tab", "Previous selection", "view", "0"),
        ("Super+0", "View all workspaces", "view", ".ui=~0"),
        ("Super+Shift+0", "Pin on all workspaces", "tag", ".ui=~0"),
        *(
            (f"Super+{mod}{i}", f"{name} {i}", fn, f".ui={1 << (i - 1)}")
            for i in range(1, 10)
            for mod, name, fn in [
                ("", "View", "view"),
                ("Shift+", "Move to", "tag"),
                ("Ctrl+", "Toggle view", "toggleview"),
                ("Ctrl+Shift+", "Toggle membership", "toggletag"),
            ]
        ),
    ],
}
ACTIONS = {row[1]: (group, row) for group, rows in GROUPS.items() for row in rows}
MODS = {"Super": 64, "Ctrl": 4, "Alt": 8, "Shift": 1}
MAX_CUSTOM = 32


@lru_cache(maxsize=512)
def parse(chord):
    if not chord:
        return 0, 0
    *mods, key = chord.split("+")
    if len(key) == 1:
        key = key.lower()
    if (
        len(set(mods)) != len(mods)
        or set(mods) - MODS.keys()
        or not re.fullmatch(r"[a-zA-Z_0-9]+", key)
    ):
        raise ValueError(f"Invalid shortcut {chord}")
    mask = sum(MODS[m] for m in mods)
    if (
        (not mask & (64 | 4 | 8) and not re.fullmatch(r"XF86\w+|Print|F[0-9]+", key))
        or (mask == 12 and re.fullmatch(r"F\d+|Delete|BackSpace", key))
        or re.match(r"(Shift|Alt|Control|Super|Meta|ISO)_|.*_Lock", key)
    ):
        raise ValueError(f"Reserved shortcut {chord}. Try adding Super.")
    x = ctypes.CDLL("libX11.so.6")
    x.XStringToKeysym.restype = ctypes.c_ulong
    sym = x.XStringToKeysym(key.encode())
    if not sym:
        raise ValueError(f"Unknown X11 key {key}")
    return mask, sym


def entries(cfg):
    for name, (group, row) in ACTIONS.items():
        yield group, name, cfg["bindings"].get(name, row[0])
    for item in cfg["custom"]:
        yield "Custom", item["command"], item["key"]


def header():
    import json

    print("/* Generated from zdwm/bindings.py. Never edit this file. */")
    print("static const Key defaults[] = {")
    for group, row in ACTIONS.values():
        chord, _, action, *arg = row
        mod, sym = parse(chord)
        if not arg:
            args = ", ".join(json.dumps(s) for s in action.split())
            action = "media" if group == "Media" else "spawn"
            arg = [".v=(const char*[]){" + args + ", NULL}"]
        print(f"    {{{mod}, {sym}, {action}, {{{arg[0]}}}}},")
    print("};")
    print(f"#define MAXCUSTOM {MAX_CUSTOM}")


if __name__ == "__main__":
    header()
