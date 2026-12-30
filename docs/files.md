# Files and terminal

[Home](../README.md) · [Installation](install.md) · [Control Center](guide.md)

**Super+E** opens Files on the current workspace. **Super+Enter** opens a regular Kitty shell. Both use the same executable. Files has its own X11 class `zdwm-files` and runs Yazi directly, so it skips shell startup. The original shell still reads its regular Bash configuration, history, completions and prompt. Automatic Kitty shell integration is disabled. Fastfetch stays off unless explicitly enabled.

## Install or upgrade

This profile targets Void's Yazi 26.9.1 and Kitty 0.48.2. Use `./install.sh --dry-run` to inspect a new installation and `./install.sh` to build and review the package transaction. Run as your desktop user. For an existing zdwm installation, use the following reversible upgrade and keep the printed snapshot path.

```sh
./install.sh --upgrade --dry-run
python3 -B scripts/migration.py upgrade
```

The upgrade snapshots the managed files and links, builds a verified release and publishes the generated profiles. Run `./install.sh --upgrade` to update an existing installation later. The first migration changes the former Alacritty and Dolphin defaults. Subsequent installs respect the saved file manager. The C scratchpad and session environment take effect at your next normal login. Existing processes keep their original environment.

| Purpose | Void packages |
| --- | --- |
| Files and desktop integration | `kitty yazi xdg-utils file jq python3-gobject` |
| Open With menu and image metadata | `rofi`, optional `exiftool` or `exiv2` |
| File picker and graphical fallback | `dbus xdg-desktop-portal xdg-desktop-portal-gtk` |
| Archive index, extraction and creation | `python3-libarchive-c 7zip fzf`, system libarchive and Python tarfile |
| PDF, video, audio, SVG | `poppler ffmpeg6 resvg` |
| Search, recent folders, X11 clipboard, drag source | `fd ripgrep zoxide xclip dragon` |
| Disks and filesystems | `udisks2 util-linux` and the existing system bus and Polkit policy |

Use a monospace Nerd Font and an Arabic fallback in Appearance. Keep `less` for text in archives and VSCodium or `vi` for bulk rename. Local trash and restore use Yazi's own trash provider. No additional automounter, indexer or preview daemon is required.

**Per-user XBPS option.** On an existing Void desktop with Yazi and the system libraries already installed, `python3 -B scripts/user-tools.py` can unpack the specific missing Kitty and helper packages with XBPS in a private root. It checks the transaction against its supported package set, refuses conflicting files and records a manifest at `~/.local/share/zdwm/tools/current/packages.json`. It needs a current signed repository index and the matching Python ABI. Put `~/.local/bin` on PATH. This installation is outside the system package database. Rerun the script after system updates to refresh it, or move to system packages by reviewing the transaction below.

```sh
sudo xbps-install kitty poppler resvg fd ripgrep fzf zoxide dragon python3-libarchive-c
```

After verifying `/usr/bin/kitty` and the system helpers, wait for sessions using the private tools to end normally before running `python3 -B scripts/user-tools.py --unlink`. It removes only matching links and retains the package tree. Avoid uninstalling any embedded terminal component.

## Open folders

```sh
zdwm-files
zdwm-files .
zdwm-files "$HOME/a folder"
zdwm-files --select "$HOME/a folder/notes.txt"
zdwm-files 'file:///tmp/Example%20folder'
zdwm-files "$HOME" /tmp /
zdwm launch files
xdg-open "$HOME"
```

A file argument selects the file in its parent. Use `--` before a name beginning with a dash. URI handling accepts local `file://` paths, including UTF-8 escapes. `zdwm-files` always starts Yazi. `zdwm launch files`, Super+E and the `inode/directory` association follow **Control Center → File Manager**. Switching to an installed Dolphin leaves its settings and bookmarks intact. Individual file associations retain their defaults. [File Picker](picker.md) controls Open and Save dialogs independently.

The session bus can activate a short-lived `org.freedesktop.FileManager1` service on demand for ShowFolders, ShowItems and ShowItemProperties. An application which already owns the bus name continues to handle requests until it exits. Browser behavior also depends on the browser and portal. Direct file paths and `--select` provide a fallback.

## Keyboard reference

Spaces between keys mean successive presses. Uppercase letters require Shift. These mappings apply in the Files manager view. Text inputs, the task list and the archive browser have separate controls. **F1** shows the current bindings for each Yazi view. See the [managed bindings](../config/yazi/keymap.toml), [versioned native keymap](https://github.com/sxyazi/yazi/blob/v26.9.1/yazi-config/preset/keymap-default.toml) and [keymap guide](https://yazi-rs.github.io/docs/configuration/keymap/).

| Scope | Keys | Action |
| --- | --- | --- |
| Desktop | Super+E · Super+Enter · Super+S | Files · terminal · scratchpad |
| Desktop | Super+C · Super+F1 | Control Center · desktop shortcuts |
| Kitty | Ctrl+Shift+C / V · Ctrl+= / − / 0 | Copy or paste text · increase, decrease or reset font size |
| Tabs | Ctrl+T · t t · t o · t h · t n | New per preference · duplicate current folder · hovered folder · home · new window |
| Tabs | Ctrl+W or t x · Ctrl+Shift+T or t u | Close while keeping the last tab · reopen last closed folder |
| Tabs | Ctrl+Tab / Ctrl+Shift+Tab · Ctrl+PageDown / PageUp · ] / [ | Next / previous |
| Tabs | Alt+1–9 or 1–9 · { / } · t r | Switch by number · move left / right · rename tab |
| Navigation | Enter · h / l · j / k · g g / G | Open · parent / enter · down / up · first / last |
| Navigation | Alt+Left / Right or H / L · Alt+Up · Ctrl+L | Back / forward · parent · edit location |
| Navigation | F9 · g b · g d · g t · F10 | Places · bookmark · downloads · trash · drives |
| Navigation | z · Z · g f | Fuzzy jump · recent folders · follow symlink |
| Selection | Space · Ctrl+A · Ctrl+R · v / V · Esc | Toggle and advance · all · invert · range select / deselect · cancel |
| Operations | Ctrl+C or y · Ctrl+X or x · Ctrl+V or p · Y | Copy files · cut · paste or extract queued items · clear queue |
| Operations | a · Ctrl+Shift+N · F2 or r · A | Create file · directory · rename selection · bulk create |
| Operations | Delete or d · Shift+Delete or D | Trash · permanent deletion with confirmation |
| Operations | Shift+O · Shift+Enter · Alt+Enter or Tab · F4 · g v | Open With · Yazi actions · properties · terminal here · VSCodium |
| Operations | g p · g s · − / _ | Inspect or set three octal permission digits · disk usage · absolute / relative symlink to copied files |
| Operations | w then Enter or x | Inspect or cancel a background task |
| Transfer | g y · g i · g r | Export file URIs · import clipboard files with confirmation · start an X11 drag |
| Text | c c · c f · c d · c n · c C | Copy absolute path · filename · directory · stem · URL |
| Search | Ctrl+F or s · S · Ctrl+S · f · / · n / N | Search filenames · search content · stop search · filter · find · next / previous match |
| Sort | , n · , a · , e · , m · , s | Natural · alphabetical · extension · modification date · size. Use uppercase to reverse |
| View | Ctrl+H or . · F5 · F3 · F6 · F7 | Hidden files · refresh · preview · parent · expand / restore preview |
| Preview | J / K | Scroll down / up or step through PDF pages |
| Archives | Enter or g a · F8 | Browse archive · compress selection |
| General | F1 or ~ · Esc · q | Help · cancel or clear (twice in some inputs) · quit window |

For bulk rename, select several entries and press F2. Edit one line per entry, save and close the editor, then review the changes. To restore trashed files, use **g t**, select the entries, press **Shift+Enter** and choose **Restore selected files**. The trash confirmation preference never suppresses permanent-delete confirmation. Native **P** explicitly forces overwrite. Use ordinary paste for collision handling.

File copy and cut use Yazi's queue across tabs. **g y** exports actual local file URIs for compatible graphical applications. **g i** copies from a `text/uri-list` clipboard and asks before importing and replacing files. The **c** shortcuts transfer text. For terminal text selection with mouse reporting active, hold Shift while dragging.

### Open With

Press **Shift+O** on the highlighted file. The centered menu shows applications registered for its MIME type, including registered AppImages. The current default appears first with a **Default** label. Type to filter, use the arrow keys and Enter, or double-click a row. Esc closes the menu.

Choose an application to open the file once. **Other Application** lists more installed applications that accept files. **Set as Default** asks which compatible application to save for that MIME type. File opens from **Enter** then use the saved association. **Reveal** opens the parent folder and **Show EXIF** shows image metadata using `exiftool` or `exiv2`. **Enter** and **g a** still browse archives. **Shift+Enter** opens Yazi’s native actions, including archive actions.

### Working with many folders

The [native limit in 26.9.1](https://github.com/sxyazi/yazi/blob/v26.9.1/yazi-actor/src/mgr/tab_create.rs) is nine tabs per window. Ctrl+T and the managed open commands start another window at the limit. Launching ten paths splits them into nine plus one. Numbered tabs retain independent navigation and cursor state while open. Click the tab strip when mouse support is enabled. Use numbers when long labels are clipped. Reopening remembers up to 32 closed folder paths in this window. It does not reconstruct selections or history.

Optional restoration records the most recently updated window's local folders under `$XDG_STATE_HOME/zdwm/tabs`. Launching without arguments restores existing paths. An explicit path always takes precedence. Multiple windows can share ordinary yanks. An archive queue stays private to its own window.

## Browse and extract

1. Hover over an archive for its list. Press **Enter** or **g a**. Use **Enter** to descend and **Alt+Left** or `../` to go up. Type to filter. **Ctrl+F** toggles a search across all internal paths.
2. For `University.zip`, descend into `University/NN` and highlight `Lecture-02.pdf`. Use **Tab** to mark multiple entries or whole folders in the current results. Use the all-path search for entries in different branches.
3. Press **Ctrl+Y**, switch to the destination tab in this window, then **Ctrl+V**. Alternatively use **Ctrl+E** in the browser, accept the displayed folder or enter an existing directory or new final folder name. Press **Enter** on the selected path mode.
4. **Selected roots** copies the chosen files or folder trees. **Full paths** retains ancestors. **Flat** discards all directories and rejects duplicate output names. Returning to the same archive recalls the last queued or extracted location. A new copy, cut or **Y** clears a pending extraction.

**Enter** on one file uses a private temporary directory for that member. Supported raster images use Kitty, PDF text is limited to the first 20 pages and text opens in a restricted pager. Other types require explicit extraction. **Esc** exits the browser. **Ctrl+C** cancels streaming. Completed files and created directories remain. Incomplete files are discarded. Overwrite confirmation defaults to no.

The browser uses libarchive headers and streams only selected file data to disk. Sequential TAR compression and solid blocks may require decoding intervening data. ZIP, 7z, TAR, TGZ, TAR.GZ, TAR.XZ, TAR.BZ2, TAR.ZST, standalone GZ/XZ and other libarchive formats depend on installed codecs. RAR variants, multi-volume archives and encrypted 7z/RAR can fail. Supported encrypted ZIPs prompt in the terminal. Passwords are never passed as command arguments or saved in the queue.

The browser rejects absolute paths, traversal, links, special files, duplicate paths and unprintable names. The index is bounded to 100,000 paths, 32 million name characters and 64 levels. Extraction enforces 8 GiB per selection and reserves 64 MiB of free space. New files have no execute bits. Filesystems must support safe publication without replacing a concurrent file. Rejected archives can still have a readable list preview.

Use **F8** on a selection, choose ZIP, 7z, TAR, TAR.GZ, TAR.BZ2 or TAR.XZ, select a compression level when applicable and supply a new filename outside the chosen trees. ZIP and 7z require a shared parent folder. Existing output files are refused. A directory tree containing links may produce an archive the strict reader will refuse.

## Preferences, previews and devices

- **File Manager** controls hidden files, extension display, pane size and visibility, sorting, mouse, tabs, archive defaults, trash confirmation and removable devices. Apply preferences before opening a new window. The bookmark editor saves independently. Reset page restores defaults to the draft.
- **F9** discovers existing XDG and home locations, including lowercase folders, without creating directories. **F10** lists existing mounts with space information, GVFS locations and available disk actions. Unmount all partitions before using **Power off**. UDisks and Polkit make the final decision. Existing network and MTP mounts remain managed by their providers.
- **Terminal** controls family, size, padding, opacity, cursor, scrollback, clipboard, theme and prompt. **Follow desktop** uses Emerald Midnight, Amethyst Dream, Arctic Frost or Desert Bloom. Kitty reloads colors without closing windows. Only the Files window reserves palette entries 232–245 for the tab strip, indicators, status and borders. Local Kitty overrides belong below the managed include in `~/.config/kitty/kitty.conf`.
- Raw `yazi` uses your standalone configuration. Files uses the generated profile. Put personal TOML overlays in `~/.config/zdwm/yazi/` as `yazi.toml`, `theme.toml` or `keymap.toml`. Tables merge recursively and arrays replace arrays. Reapply the theme or run `zdwm doctor --theme --fix` to regenerate. Never edit generated files.
- Native previews cover folders, source and text, images, SVG, PDFs, videos and archives. Audio uses ffprobe and optional embedded artwork. Office previews read a small XML excerpt from supported ZIP-based documents. Thumbnails are bounded to 900 pixels per side. Launch trims recognized old thumbnails above a soft 256 MiB cache target. **Clear cache** handles the managed preview cache only.

## Troubleshooting

Run `zdwm shortcuts --list`, `zdwm doctor --theme`, `xdg-mime query default inode/directory` and `yazi --version`. The expected handler is `zdwm-files.desktop`. Check `command -v kitty zdwm-files ya fzf 7z pdftoppm`. Use `zdwm-files .` to bypass browser or session-bus caching. A pre-upgrade supervisor may defer settings it cannot parse until the next login. Existing applications need no forced restart.

If previews are slow, toggle F3 and check graphics acceleration. Software rendering can cost considerable memory. Remote SSH hosts need compatible terminfo. Use `kitten ssh host` when appropriate or `TERM=xterm-256color ssh host` for a session on a host without Kitty terminfo. Shell startup files and integrated terminals remain independent.

## Recovery and optional cleanup

Run from the same checkout with the original user and XDG environment. Set `snapshot` to the path printed by the upgrade. Review the check before restoring.

```sh
python3 -B scripts/migration.py check "$snapshot"
python3 -B scripts/migration.py restore "$snapshot"
```

The check verifies original file digests and release targets and refuses conflicting later changes. Keep the previous release and render available. Save and reconcile reported edits before retrying. Restoration changes the installed links, managed defaults and files, leaving your checkout, packages and personal application data in place. Allow a normal login to pick up the previous binaries. Use `scripts/user-tools.py --unlink` through Python only if retiring private tools after their sessions end.

Keep Alacritty while an existing session needs it. Only after starting and verifying a fresh Codex session in Kitty and finishing the old sessions, inspect `xbps-remove -n alacritty`. If it lists only the intended application, run `sudo xbps-remove alacritty`.

Dolphin cleanup is separate and optional. First choose Yazi and verify the folder handler. After Dolphin exits normally, review `xbps-remove -n dolphin`. If the transaction contains only Dolphin and you no longer need the fallback, run `sudo xbps-remove dolphin`. Avoid recursive and orphan cleanup. Retain KDE components required by other applications.
