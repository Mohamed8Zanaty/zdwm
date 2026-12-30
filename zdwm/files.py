"""XDG directory launcher and interactive actions for the managed Yazi profile."""

import json
import os
import re
import shutil
import subprocess as sp
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import model
from .file_config import cache_dir

BOOKMARKS = model.CONFIG / "places"
SESSION = model.STATE / "tabs"


def local(value):
    if re.match(r"^[a-zA-Z][\w+.-]*:", value):
        url = urlsplit(value)
        if (
            url.scheme != "file"
            or url.netloc.lower() not in ("", "localhost")
            or not url.path.startswith("/")
            or url.query
            or url.fragment
        ):
            raise ValueError("Only local file URIs are supported")
        value = unquote(url.path, errors="strict")
    if not value or "\0" in value:
        raise ValueError("Invalid file name")
    return Path(value).expanduser().absolute()


def trim_cache(limit=256 << 20):
    cache = cache_dir()
    if cache.is_symlink() or not cache.is_dir():
        return 0
    total = removed = 0
    items = []
    for file in cache.iterdir():
        if (
            re.fullmatch(r"[a-zA-Z0-9]{26}(?:\.jpg)?", file.name)
            and not file.is_symlink()
            and file.is_file()
        ):
            try:
                info = file.stat()
                items.append((info.st_mtime, file, info.st_size))
            except FileNotFoundError:
                continue
    for stamp, file, size in sorted(items, reverse=True):
        total += size
        if not limit or total > limit and time.time() - stamp > 120:
            file.unlink(missing_ok=True)
            removed += size
    return removed


def launch(paths, *, detach=False):
    c = model.load()
    if not paths and c["restore_tabs"] and SESSION.is_file():
        try:
            paths = [
                p
                for p in SESSION.read_text().split("\0")
                if isinstance(p, str) and p.startswith("/") and Path(p).is_dir()
            ][:9]
        except (OSError, ValueError, TypeError):
            paths = []
    entries = [str(local(p)) for p in paths] or [str(model.HOME)]
    env = dict(
        os.environ,
        TERMINAL="kitty",
        YAZI_CONFIG_HOME=str(model.GEN / "yazi"),
        ZDWM_NEW_TAB=c["new_tab"],
        ZDWM_EXTENSIONS="yes" if c["show_extensions"] else "no",
        ZDWM_RESTORE=str(SESSION) if c["restore_tabs"] else "",
    )
    # Clients launched by a display manager's session bus can have a minimal PATH.
    env["PATH"] = os.pathsep.join(
        dict.fromkeys(
            [str(model.HOME / ".local/bin"), str(model.ROOT / "bin"), *os.get_exec_path()]
        )
    )
    env.pop("YAZI_ID", None)
    env.pop("YAZI_LEVEL", None)
    trim_cache()
    exe = model.ROOT / "scripts/yazi.sh"
    # An explicit child executable bypasses shell startup. Hand modified keys to Yazi.
    args = [
        "kitty",
        "--config",
        str(model.CONFIG.parent / "kitty/kitty.conf"),
        "--config",
        str(model.CONFIG / "live/files.conf"),
        "--class",
        "zdwm-files",
        "--name",
        "zdwm-files",
        "--title",
        "Files",
        "-o",
        "clear_all_shortcuts=yes",
        "-o",
        "map=ctrl+equal change_font_size all +1",
        "-o",
        "map=ctrl+minus change_font_size all -1",
        "-o",
        "map=ctrl+0 change_font_size all 0",
        "-o",
        "map=ctrl+shift+v paste_from_clipboard",
        "-o",
        "map=ctrl+shift+c copy_to_clipboard",
    ]
    for start in range(0, len(entries), 9):
        cmd = [*args, str(exe), *entries[start : start + 9]]
        if detach or start + 9 < len(entries):
            sp.Popen(
                cmd,
                env=env,
                start_new_session=True,
                close_fds=True,
                stdin=sp.DEVNULL,
                stdout=sp.DEVNULL,
                stderr=sp.DEVNULL,
            )
        else:
            os.execvpe(cmd[0], cmd, env)


def pick(title, values):
    if not values:
        return None
    labels = "".join(f"{i}\t{clean(v)}\n" for i, v in enumerate(values))
    out = sp.run(
        [
            "fzf",
            "--no-multi",
            "--layout=reverse",
            "--border",
            "--prompt",
            clean(title) + "  › ",
            "--delimiter=\\t",
            "--with-nth=2..",
        ],
        text=True,
        input=labels,
        stdout=sp.PIPE,
        env=picker_env(),
    )
    return values[int(out.stdout.split("\t")[0])] if not out.returncode else None


def picker_env():
    return dict(os.environ, FZF_DEFAULT_OPTS="", FZF_DEFAULT_OPTS_FILE="/dev/null")


def clean(text):
    return "".join(c if c.isprintable() else "?" for c in str(text))


def bookmarks():
    return BOOKMARKS.read_text().splitlines() if BOOKMARKS.is_file() else []


def save_places(values):
    from .store import write

    write(BOOKMARKS, "".join(p + "\n" for p in dict.fromkeys(values) if p and p.isprintable()))


def places():
    result = {}

    def add(name, path):
        if path.is_dir() and path not in result.values():
            result[name] = path

    add("Home", model.HOME)
    config = model.CONFIG.parent / "user-dirs.dirs"
    if config.is_file():
        for name, path in re.findall(r'^XDG_(\w+)_DIR="([^"]+)"', config.read_text(), re.M):
            folder = Path(path.replace("$HOME", str(model.HOME)))
            if folder.is_absolute():
                add(name.title(), folder)
    for name in (
        "desktop",
        "documents",
        "downloads",
        "projects",
        "applications",
        "university",
        "univercity",
        "courses",
        "pictures",
        "music",
        "videos",
    ):
        for variant in (name, name.title()):
            label = "University" if name == "univercity" else name.title()
            if label not in result:
                add(label, model.HOME / variant)
    for path in bookmarks():
        add("★ " + path, local(path))
    add("Filesystem", Path("/"))
    return result


def emit(*args):
    sp.run(["ya", "emit", *args], check=True)


def change(path):
    if path and Path(path).is_dir():
        emit("cd", "--raw", str(path))


def locations(download=False):
    paths = places()
    if download:
        path = paths.get("Download", paths.get("Downloads"))
        if not path:
            raise ValueError("No existing Downloads location. Use F9 to choose a folder.")
        return change(path)
    items = {f"{k}   {v}": v for k, v in paths.items()}
    actions = ["Drives and mounts", "Add current directory", "Remove bookmark"]
    if not os.getenv("ZDWM_PICKER"):
        actions.insert(0, "Trash")
    selected = pick("Places", [*items, *actions])
    if selected == "Trash":
        emit("plugin", "trash")
    elif selected == "Drives and mounts":
        drives()
    elif selected == "Add current directory":
        save_places([*bookmarks(), str(Path.cwd())])
    elif selected == "Remove bookmark":
        path = pick("Remove bookmark", bookmarks())
        if path:
            save_places([p for p in bookmarks() if p != path])
    elif selected:
        change(items[selected])


def mounted():
    data = json.loads(
        sp.check_output(["findmnt", "-J", "-l", "-o", "TARGET,SOURCE,FSTYPE,USED,AVAIL", "--real"])
    )
    return [
        d
        for d in data["filesystems"]
        if d["target"] != "/" and not d["target"].startswith(("/boot", "/var/", "/usr/"))
    ]


def drives():
    items = {}
    for d in mounted():
        target = d["target"]
        items[f"Open   {target}  ·  {d['source']}  ·  {d['used']} used  {d['avail']} free"] = (
            "open",
            target,
        )
    gvfs = Path(os.environ.get("XDG_RUNTIME_DIR", "/nonexistent")) / "gvfs"
    if gvfs.is_dir():
        for path in gvfs.iterdir():
            items[f"Open   {path.name}"] = ("open", path)
    devices = json.loads(
        sp.check_output(
            [
                "lsblk",
                "--tree",
                "-J",
                "-p",
                "-o",
                "PATH,TYPE,RM,HOTPLUG,TRAN,LABEL,FSTYPE,SIZE,MOUNTPOINTS,MODEL",
            ]
        )
    )
    for disk in devices["blockdevices"]:
        if disk["type"] != "disk":
            continue
        removable = disk["rm"] or disk["hotplug"] or disk["tran"] == "usb"
        if not removable and model.load()["external_only"]:
            continue
        parts = disk.get("children", [disk])
        for p in parts:
            if (
                not p["fstype"]
                or p["fstype"] in ("swap", "crypto_LUKS", "LVM2_member")
                or p.get("children")
            ):
                continue
            points = [m for m in p["mountpoints"] if m]
            if any(not m.startswith(("/media/", "/run/media/", "/mnt/")) for m in points):
                continue
            label = f"{p['label'] or disk['model'] or p['fstype']}   {p['size']}   {p['path']}"
            verb = "unmount" if points else "mount"
            items[verb.title() + "   " + label] = (verb, p["path"])
        if removable and not any(any(p["mountpoints"]) or p.get("children") for p in parts):
            items["Power off   " + disk["path"] + "   " + (disk["model"] or "")] = (
                "power-off",
                disk["path"],
            )
    if not items:
        raise ValueError("No external devices or existing mounts found")
    key = pick("Storage", list(items))
    if not key:
        return
    verb, target = items[key]
    if verb == "open":
        return change(target)
    if verb != "mount" and input(f"{clean(key)}? [y/N] ").lower() != "y":
        return
    sp.run(["udisksctl", verb, "-b", target], check=True)
    if verb == "mount":
        change(
            sp.check_output(
                ["findmnt", "-n", "-r", "--output", "TARGET", "--source", target], text=True
            )
            .strip()
            .replace(r"\x20", " ")
        )


def metadata(path, cache):
    import zipfile

    if path.suffix.lower() in (".docx", ".odt", ".xlsx", ".ods", ".pptx", ".odp"):
        from xml.etree import ElementTree

        with zipfile.ZipFile(path) as archive:
            for name in (
                "word/document.xml",
                "content.xml",
                "xl/sharedStrings.xml",
                "ppt/slides/slide1.xml",
            ):
                if name in archive.NameToInfo and archive.getinfo(name).file_size < 2**20:
                    root = ElementTree.fromstring(archive.read(name))
                    print(" ".join(root.itertext())[:5000])
                    return
        print("No small text section found")
        return
    data = json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-show_entries",
                "format=duration,bit_rate:format_tags=title,artist,album,date:stream=codec_name:stream_disposition=attached_pic",
                "-of",
                "json",
                path,
            ],
            timeout=4,
        )
    )
    info = data.get("format", {})
    print(path.name, str(info.get("duration", "?")) + " s", sep="\n")
    for key, value in info.get("tags", {}).items():
        print(key.title(), str(value)[:120])
    if (
        cache.parent == cache_dir()
        and not cache.exists()
        and any(s.get("disposition", {}).get("attached_pic") for s in data.get("streams", []))
    ):
        sp.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-n",
                "-protocol_whitelist",
                "file",
                "-i",
                path,
                "-map",
                "0:v:0",
                "-frames:v",
                "1",
                "-vf",
                "scale=480:-2",
                "-f",
                "image2",
                "-c:v",
                "mjpeg",
                cache,
            ],
            timeout=6,
        )


def bus():
    from gi.repository import Gio, GLib

    name = "org.freedesktop.FileManager1"
    loop = GLib.MainLoop()
    xml = (
        '<node><interface name="'
        + name
        + '">'
        + "".join(
            f'<method name="{method}"><arg type="as" direction="in"/><arg type="s" direction="in"/></method>'
            for method in ("ShowFolders", "ShowItems", "ShowItemProperties")
        )
        + "</interface></node>"
    )
    interface = Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]

    def handle(conn, sender, path, iface, method, params, inv):
        try:
            uris = params.unpack()[0]
            paths = [str(local(uri)) for uri in uris]
            if method == "ShowItemProperties":
                sp.Popen(["kitty", "--hold", "gio", "info", "--", *paths], start_new_session=True)
            elif model.load()["files"] == "dolphin":
                sp.Popen(
                    ["dolphin", *(["--select"] if method != "ShowFolders" else []), *paths],
                    start_new_session=True,
                )
            else:
                launch(paths, detach=True)
            inv.return_value(None)
        except (ValueError, OSError) as exc:
            inv.return_dbus_error(name + ".Error", str(exc))

    def register(conn, _):
        conn.register_object("/org/freedesktop/FileManager1", interface, handle, None, None)

    Gio.bus_own_name(
        Gio.BusType.SESSION,
        name,
        Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
        register,
        None,
        lambda *_: loop.quit(),
    )
    GLib.timeout_add_seconds(12, loop.quit)
    loop.run()


def action(op, paths):
    if op == "--open-with":
        from .open_with import open_with

        return open_with(Path(paths[0]))
    if op == "--bus":
        os.environ["PATH"] = (
            str(model.HOME / ".local/bin") + os.pathsep + os.environ.get("PATH", os.defpath)
        )
        return bus()
    if op == "--metadata":
        return metadata(*map(Path, paths))
    if op == "--edit":
        editor = ["codium", "--wait"] if shutil.which("codium") else ["vi"]
        os.execvp(editor[0], [*editor, "--", *paths])
    if op == "--places" or op == "--downloads":
        return locations(op == "--downloads")
    if op == "--bookmark":
        return save_places([*bookmarks(), str(Path.cwd())])
    if op == "--drives":
        return drives()
    if op == "--permissions":
        path = Path(paths[0])
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Select a regular file or directory")
        number = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            mode = input(
                f"{clean(path)}   {os.fstat(number).st_mode & 0o7777:04o}   New mode (three octal digits, blank cancels)  "
            )
            if re.fullmatch("[0-7]{3}", mode):
                os.fchmod(number, int(mode, 8))
        finally:
            os.close(number)
        return
    if op == "--size":
        sp.run(["du", "-sh", "--", *paths], check=True)
        input("Enter to return ")
        return
    if op == "--export":
        data = "".join(Path(p).absolute().as_uri() + "\r\n" for p in paths)
        sp.run(
            ["xclip", "-selection", "clipboard", "-t", "text/uri-list", "-i"],
            input=data.encode(),
            check=True,
        )
        return
    if op == "--import":
        data = sp.check_output(
            ["xclip", "-selection", "clipboard", "-t", "text/uri-list", "-o"], text=True, timeout=4
        )
        files = [local(p) for p in data.splitlines() if p.startswith("file://")]
        if (
            files
            and input(f"Copy {len(files)} items into {clean(Path.cwd())}? [y/N] ").lower() == "y"
        ):
            sp.run(["cp", "-iR", "--", *files, "."], check=True)
        return
    if op in ("--archive", "--compress", "--extract"):
        from .archives import interactive

        return interactive(op, paths)
    raise ValueError("Unknown action")


def main(args):
    try:
        if args and args[0] in ("--select", "--window", "--"):
            return launch(args[1:], detach=args[0] == "--window")
        if not args or not args[0].startswith("--"):
            return launch(args)
        return action(args[0], args[1:])
    except (KeyboardInterrupt, EOFError):
        return 130
    except Exception as e:
        print("Files ·", clean(e), file=sys.stderr)
        if (
            sys.stdin.isatty()
            and args
            and args[0] not in ("--metadata", "--run", "--window", "--bus")
        ):
            input("Enter to return ")
        elif shutil.which("notify-send") and "--metadata" not in args:
            sp.run(["notify-send", "-a", "Files", "Files", clean(e)])
        return 1
