# File Picker

[Home](../README.md) · [Files and terminal](files.md) · [Installation](install.md)

## First use and recovery

The [reversible upgrade](files.md#install-or-upgrade) installs a picker for the current user's dwm sessions. Log out normally after finishing your work, log back in to zdwm and reopen Firefox. The window manager and portal front end read their startup configuration at login. Keep the existing desktop running until you are ready to switch.

Open **Control Center → File Picker** or run `zdwm settings "File Picker"`. Apply changes before testing. Adjust width and height from 30 to 100 percent of the usable monitor area. The default is 70 by 65 percent, centered above the requester. Turning centering off starts the dialog at the work area's upper left. Use the configured mouse modifier with left-drag to move or right-drag to resize. The picker uses the desktop palette, focused border, Picom shadows, corners and fade settings with an opaque background. **Super+E** and opening directories still launch the tiled `zdwm-files` profile.

To switch back, click **Restore graphical file picker** and **Apply**, or run `zdwm picker restore`. A running zdwm backend routes new requests to GTK immediately. Restart Firefox and start a fresh session for portal discovery and toolkit preferences. Run `zdwm picker enable` to enable Yazi again. File manager preferences are independent. For a full upgrade rollback use the [migration snapshot](files.md#recovery-and-optional-cleanup) before making further changes.

## Choosing files

| Action | Keys or mouse |
| --- | --- |
| Enter a folder or confirm files | Enter |
| Confirm marked items, or the current folder in a folder request | Ctrl+Enter |
| Mark an eligible item | Space. Single selection replaces the previous mark |
| Mark all eligible items in the listing for multiple selection | Ctrl+A |
| Clear marks | Ctrl+U |
| Cancel the request from navigation | Esc, q, Ctrl+C or close the window |
| Parent, back, forward | Alt+Up, Alt+Left, Alt+Right |
| Edit location, search names, end search | Ctrl+L, Ctrl+F, Ctrl+S |
| Toggle hidden entries, toggle preview | Ctrl+H, F3 |
| Cycle the supplied filters and All types | F6 |
| Bookmarks and places, storage, help | F9, F10, F1 |
| Navigate with the mouse | Scroll, click to highlight, right-click to enter or mark |

The header shows the path and selection count or suggested name. The footer changes with the request. The preview pane uses Yazi's image, PDF, video and archive previewers with the [Files dependencies](files.md#install-or-upgrade). Open mounted external storage by path or via F10. Mounts still require normal system authorization.

**Save As** starts in the suggested folder when accessible. Use Ctrl+Enter to edit the suggested name, then Enter to confirm. Enter on a file also opens the name prompt. Press **y** explicitly to replace an existing file. **n** or Esc backs out of that confirmation. Esc closes an input first. Cancel from the main view to withdraw the entire request. The picker returns a destination. The application performs any write, upload or send and may act immediately upon receiving a selection.

Glob and MIME filters are checked at confirmation. All entries stay visible for navigation. Press F6 to change the active type. MIME matching uses filename metadata, so an unfamiliar extension may require All types. Only local filesystem paths, including mounted filesystems, are supported. The GTK backend handles requests with additional application controls and the separate `SaveFiles` operation for multiple suggested names.

## Application support

| Application | Integration and limitations |
| --- | --- |
| Firefox | The install-default local profile gets a marked `user.js` preference for [the file picker](https://raw.githubusercontent.com/mozilla-firefox/firefox/main/modules/libpref/init/StaticPrefList.yaml), set to 1. Restore reapplies the previous integer, normally 2 for automatic selection. External or symlinked profiles are skipped. Firefox owns `prefs.js`. Enable “Always ask you where to save files” in the test profile to exercise Save As. |
| Chromium and Chromium web apps | Portal-aware builds use the session service. Built-in browser downloads may skip a dialog. |
| WhatsApp | The native [ZapFast 0.22.2 attachment action](https://github.com/crmne/zapfast/blob/v0.22.2/src/backend/worker.rs#L8746-L8761) uses a Rust multi-file dialog. The portal-enabled rfd build goes through FileChooser. Web sessions and PWAs inherit the browser's behavior. |
| VSCodium | The standard Linux Open File dialog works through Electron. An editor's own simplified dialog or remote explorer can bypass it. |
| Discord | The desktop build depends on its bundled Electron version and the particular attachment action. Web sessions follow the browser. |
| Telegram Desktop | Native Qt dialogs can use portals. Custom media and chat views stay within Telegram. |
| Electron | Applications using [native dialog APIs](https://www.electronjs.org/docs/latest/api/dialog/) can use portals. A bundled runtime can choose its own backend. |
| GTK 3 and 4 | Native choosers can opt in per process with `zdwm picker gtk3 PROGRAM` or `zdwm picker gtk4 PROGRAM`. These set GTK_USE_PORTAL or GDK_DEBUG for that launch. Embedded chooser widgets remain application-controlled. |
| Qt | With managed Qt themes, qt5ct and qt6ct use xdgdesktopportal for default standard dialogs. Existing custom selections stay intact. For a single application try `zdwm picker qt PROGRAM`. A dialog opened before portal detection finishes can fall back to Qt. |
| Flatpak | Portal requests go through the host front end and document portal. No sandbox flags, permission overrides or extra filesystem grants are used. |

For per-process options, quit the target application first so a running instance does not handle the new command. The session has no blanket GTK or Electron override. Custom dialogs remain available in their original applications.

## How activation works

Void packages provide D-Bus, xdg-desktop-portal, xdg-desktop-portal-gtk, Python GObject, Kitty and Yazi. This integration was tested with xdg-desktop-portal 1.22.2 and Yazi 26.9.1 on X11. The session publishes its X display and lookup paths to the existing session bus. D-Bus activates one user service on demand. No systemd unit, additional runit service, portal restart command or startup loop is needed.

The installer registers `~/.local/share/xdg-desktop-portal/portals/zdwm.portal` and a user service under `~/.local/share/dbus-1/services`. The only managed route under `[preferred]` in `~/.config/xdg-desktop-portal/dwm-portals.conf` is `org.freedesktop.impl.portal.FileChooser=zdwm;gtk`. Other defaults and routes stay intact. A marker saves a displaced chooser route. The GTK entry allows portal discovery to fall back when the zdwm implementation is unavailable. A crash after launch cancels the request without opening a second dialog.

Void also offers xdg-desktop-portal-termfilechooser 1.5.0. The [reviewed C implementation](https://github.com/hunkyburrito/xdg-desktop-portal-termfilechooser/blob/ed89c164c28f353d636a8ac68c7e35ce37f882bd/src/filechooser/filechooser.c) uses a shared per-user result path, waits synchronously and omits the X11 parent and filters from the wrapper arguments. Its [Yazi wrapper](https://github.com/hunkyburrito/xdg-desktop-portal-termfilechooser/blob/ed89c164c28f353d636a8ac68c7e35ce37f882bd/contrib/yazi-wrapper.sh) can substitute the working directory for an empty result. To handle concurrent and cancelled requests, zdwm ships its own [Gio backend](../zdwm/portal.py) implementing the [FileChooser backend interface](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.impl.portal.FileChooser.html). There is no external source build.

The backend checks the portal owner's bus identity. Each request has a private temporary directory, a dedicated Kitty process and a 15-second startup deadline. The X11 instance carries the numeric parent ID. A missing or hidden parent falls back to the active window without changing tags. The picker validates Yazi's `--chooser-file` output against explicitly confirmed paths with NUL separators before returning escaped file URIs. Temporary request data is removed on completion, cancellation or launch failure. The optional last folder is stored privately in `~/.local/state/zdwm/picker-directory`. Suggested folders take precedence. Turn off remembering to stop reading and updating it.

## Local verification

Run `zdwm doctor` and exercise the public portal from the settings page or terminal. The tests report counts and leave writing and sending disabled.

```sh
zdwm picker single
zdwm picker multiple
zdwm picker folder
zdwm picker folders
zdwm picker save
```

Open [the local HTML fixture](../tests/picker.html) from the checkout with disposable files. It has two file inputs, a local text download and no network endpoint. For repeatable checks run `make test build` and `make x11`. The X11 suite uses authenticated Xvfb displays, separate session buses and a disposable home. Set `ZDWM_PICKER_ONLY=1` for just the picker checks. The suite checks portal interface availability. Testing an actual screen share requires a session with a working capture provider and PipeWire.

With xrandr available the suite also creates two logical monitors on a 2700 × 900 display, moves the requester to the smaller one, then focuses an unrelated window on the larger one. It verifies the picker position, size and focus restoration against the requester's monitor.

### Verification on Void

The integration was exercised using isolated home directories, X11 displays and session buses. Firefox 162.0.2 returned one file, multiple files and a local Save As destination. VSCodium 1.143.17232 opened a disposable document through Electron. GTK 3 and 4 native choosers and Qt 6 QFileDialog returned selections. The picker displayed PNG, PDF, MP4 and ZIP previews.

ZapFast's attachment call was tested separately using rfd 0.17.2 with the same portal features. The demo backend simulates the action. No live chat was used. Discord, Telegram, Qt 5, standalone Chromium and Flatpak were not verified end to end. External drives and live screen capture require separate hardware or session checks.
