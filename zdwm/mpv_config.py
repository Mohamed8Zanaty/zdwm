"""MPV package discovery and per-theme player configuration."""

import hashlib
import json
import shutil
from pathlib import Path
from urllib.request import urlopen

from . import model

VIDEO_MIMES = (
    "video/mp4",
    "video/x-m4v",
    "video/webm",
    "video/x-matroska",
    "video/quicktime",
    "video/x-msvideo",
    "video/vnd.avi",
    "video/mpeg",
    "video/mp2t",
    "video/ogg",
    "video/x-flv",
    "video/x-ms-wmv",
    "video/x-ms-asf",
    "video/3gpp",
    "video/3gpp2",
)
THUMBFAST = "9e1367639770b376749e9f5daaac807fce0fd03a"
SHA256 = "efeb0280399d1e74000421e314b9a915dcefafaa422caaac57277e6cf6d57c94"


def autoload(name):
    return any(
        (base / "scripts" / name).is_file()
        for base in (model.CONFIG.parent / "mpv", model.HOME / ".mpv", Path("/etc/mpv"))
    )


def package_file(name):
    for prefix in (Path("/usr"), model.DATA / "mpv/usr"):
        if (prefix / name).is_file():
            return prefix / name
    return None


def runtime():
    for program, engine in (
        ("deno", "deno"),
        ("qjs", "quickjs"),
        ("qjs-qjs", "quickjs"),
        ("qjs-ng", "quickjs"),
        ("node", "node"),
    ):
        path = shutil.which(program)
        if path:
            return f"{engine}:{path}"
    return None


def dependencies():
    if not runtime():
        yield "quickjs"
    if not autoload("uosc/main.lua") and not package_file("share/mpv/scripts/uosc/main.lua"):
        yield "uosc"
    if not autoload("mpris.so") and not package_file("lib/mpv-mpris/mpris.so"):
        yield "mpv-mpris"


def install_thumbfast():
    if autoload("thumbfast.lua"):
        return
    from .store import write

    target = model.DATA / "mpv/thumbfast.lua"
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == SHA256:
        return
    url = f"https://raw.githubusercontent.com/po5/thumbfast/{THUMBFAST}/thumbfast.lua"
    with urlopen(url, timeout=30) as response:
        data = response.read(1024 * 1024)
    model.require(hashlib.sha256(data).hexdigest() == SHA256, "Invalid thumbfast download")
    write(target, data)


def configure(text):
    include = f'include="{model.GEN}/mpv/mpv.conf"'
    return text if include in text.splitlines() else include + "\n" + text


def render(c, p):
    source = model.ROOT / "config/mpv"
    folder = model.GEN / "mpv"
    lines = [(source / "mpv.conf").read_text().rstrip()]
    uosc = package_file("share/mpv/scripts/uosc/main.lua")
    if uosc and not autoload("uosc/main.lua"):
        lines += [f'script="{uosc.parent}"', f'osd-fonts-dir="{uosc.parents[2]}/fonts"']
    mpris = package_file("lib/mpv-mpris/mpris.so")
    if mpris and not autoload("mpris.so"):
        lines.append(f'script="{mpris}"')
    thumb = model.DATA / "mpv/thumbfast.lua"
    if thumb.is_file() and not autoload("thumbfast.lua"):
        lines.append(f'script="{thumb}"')
    downloader = shutil.which("yt-dlp")
    if downloader:
        lines.append(f'script-opt="ytdl_hook-ytdl_path={downloader}"')
    engine = runtime()
    if engine:
        lines.append(f'ytdl-raw-options="js-runtimes={engine}"')
    lines += [
        f'osd-font="{c["mono"]}"',
        f'sub-font="{c["font"]}"',
        f'script-opt="zdwm-theme={folder}/theme.json"',
        f'script="{folder}/zdwm.lua"',
        "",
        "[zdwm-arabic-subtitles]",
        'profile-cond=({ar=true, ara=true})[get("current-tracks/sub/lang", "")]',
        "profile-restore=copy",
        f'sub-font="{c["arabic_font"]}"',
        "",
        "[default]",
    ]
    roles = {
        "foreground": "primary",
        "foreground_text": "on_accent",
        "background": "surface",
        "background_text": "text",
        "window_border": "border",
        "curtain": "shadow",
        "success": "success",
        "error": "error",
        "match": "secondary",
        "heatmap": "primary",
    }
    theme = {
        "osd-color": p["text"],
        "osd-outline-color": p["background"],
        "uosc-color": ",".join(f"{key}={p[role][1:]}" for key, role in roles.items()),
    }
    return {
        "mpv/mpv.conf": "\n".join(lines) + "\n",
        "mpv/theme.json": json.dumps(theme) + "\n",
        "mpv/zdwm.lua": (source / "zdwm.lua").read_text(),
    }
