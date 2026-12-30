"""Select and launch XDG applications for a local file."""

import shutil
import subprocess as sp

from gi.repository import Gio, GLib

from . import model
from .files import clean


def applications(mime):
    default = Gio.AppInfo.get_default_for_type(mime, False)
    handlers = Gio.AppInfo.get_all_for_type(mime)
    if default:
        handlers = [app for app in handlers if not default.equal(app)]
    handlers.sort(key=lambda app: app.get_display_name().casefold())
    return [default, *handlers] if default else handlers, default


def app_icon(app):
    icon = app.get_icon()
    if isinstance(icon, Gio.ThemedIcon):
        return icon.get_names()[0]
    if isinstance(icon, Gio.FileIcon):
        return icon.get_file().get_path() or "application-x-executable"
    return "application-x-executable"


def menu(title, detail, rows, *, active=False):
    theme = model.GEN / "launcher.rasi"
    if not theme.is_file():
        theme = model.ROOT / "config/rofi/emerald.rasi"
    args = [
        "rofi",
        "-no-config",
        "-dmenu",
        "-no-custom",
        "-show-icons",
        "-format", "i",
        "-p", title,
        "-mesg", GLib.markup_escape_text(clean(detail)),
        "-icon-theme", model.load()["icons"],
        "-theme", theme,
        "-theme-str", "mainbox { children: [ inputbar, message, listview ]; }",
    ]
    if active:
        args += ["-a", "0", "-theme-str", "element normal active { text-color: @accent; }"]
    data = "".join(f"{clean(label)}\0icon\x1f{clean(icon)}\n" for label, icon in rows)
    result = sp.run(args, input=data, text=True, stdout=sp.PIPE)
    if result.returncode == 1:
        return None
    result.check_returncode()
    return int(result.stdout.strip())


def choose_app(title, detail, apps, default=None, actions=()):
    rows = [
        (
            app.get_display_name() + (" (Default)" if default and default.equal(app) else ""),
            app_icon(app),
        )
        for app in apps
    ]
    return menu(title, detail, [*rows, *actions], active=default is not None)


def open_with(path):
    file = Gio.File.new_for_path(str(path))
    info = file.query_info("standard::content-type", Gio.FileQueryInfoFlags.NONE, None)
    mime = info.get_content_type()
    detail = f"{path.name}  ·  {Gio.content_type_get_mime_type(mime) or mime}"
    apps, default = applications(mime)
    actions = []
    if apps:
        actions.append(("Set as Default…", "emblem-default"))
    actions += [
        ("Other Application…", "application-x-executable"),
        ("Reveal", "folder-open"),
    ]
    if mime.startswith("image/"):
        actions.append(("Show EXIF", "image-x-generic"))
    selected = choose_app("Open With", detail, apps, default, actions)
    if selected is None:
        return
    if selected < len(apps):
        apps[selected].launch([file], None)
        return

    action = actions[selected - len(apps)][0]
    if action == "Reveal":
        Gio.AppInfo.launch_default_for_uri(file.get_parent().get_uri(), None)
    elif action == "Show EXIF":
        if shutil.which("exiftool"):
            command = ["exiftool"]
        elif shutil.which("exiv2"):
            command = ["exiv2", "-pe"]
        else:
            raise ValueError("Install exiftool or exiv2 to display EXIF metadata")
        sp.run([*command, str(path.absolute())], check=True)
        input("Press Enter to return ")
    elif action == "Set as Default…":
        selected = choose_app("Set as Default", detail, apps, default)
        if selected is not None:
            apps[selected].set_as_default_for_type(mime)
    else:
        other = sorted(
            (
                app
                for app in Gio.AppInfo.get_all()
                if app.should_show() and (app.supports_files() or app.supports_uris())
            ),
            key=lambda app: app.get_display_name().casefold(),
        )
        if not other:
            raise ValueError("No installed applications accept files")
        selected = choose_app("Other Application", detail, other)
        if selected is not None:
            other[selected].launch([file], None)
