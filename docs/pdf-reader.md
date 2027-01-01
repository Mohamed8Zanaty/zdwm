# Reading and annotating PDFs

[Home](../README.md) · [Install](install.md) · [Files](files.md)

Open a PDF from Yazi, the application launcher or a terminal. Zathura starts with the original page colors. Press **F8** to mark the current page, **Ctrl+S** to save and **F8** to return. The reader stays open. The editor exits when you close it.

![The annotation toolbar over a generated page with highlights, pen strokes and a note](screenshots/pdf-annotations.png)

## Install or upgrade on Void

Run as your desktop user in a trusted checkout. The installer checks XBPS, keeps a working PDF plugin and offers missing packages for review. Choose the upgrade command for an existing installation.

```sh
./install.sh --dry-run
./install.sh --packages
# Existing installation
./install.sh --upgrade --packages
```

- Reading requires Zathura, a session bus and one PDF plugin. The installer prefers `zathura-pdf-mupdf` and can select `zathura-pdf-poppler` if MuPDF is unavailable. Keep one plugin installed. Use a build with the `$DBUS` exec variable. The tested versions were Zathura 2026.12.22 and pdf-mupdf 2026.12.23.
- Editing uses `gtk+3`, `python3-gobject`, `python3-cairo`, `poppler-glib` and `python3-pikepdf`. Poppler GLib supplies selection and rendering for the editor. It can coexist with the MuPDF viewer plugin. The existing Yazi PDF preview uses `pdftoppm` from `poppler`.
- These are separate distribution packages. The [zdwm license](../LICENSE) covers the original integration code. Upstream components retain their own licenses, including [MuPDF](https://mupdf.com/), [Poppler](https://poppler.freedesktop.org/) and [pikepdf](https://github.com/pikepdf/pikepdf). The repository ships no PDF engine binaries.

## Reading

| Shortcut | Action |
| --- | --- |
| F8 | Open the editor in normal or fullscreen mode |
| Ctrl+R | Toggle dark pages |
| j / k, wheel | Scroll vertically |
| J / K | Next or previous page |
| gg / G / 12G | First, last or a numbered page |
| s / a | Fit width or fit page |
| + / − / = | Zoom in, zoom out or reset |
| d / D | Toggle facing pages or change the first column |
| /, n, N | Search, next match, previous match |
| Tab / Enter | Toggle the index or follow the selected entry |
| f | Follow a numbered link |
| `:bmark study` / `:bjump study` | Save or revisit a bookmark |
| Drag across text | Copy to the system clipboard |
| F11 / R / q | Fullscreen, reload or quit |

The continuous view uses a six-page render cache, 45-pixel scroll steps and automatic file monitoring. Zathura stores bookmarks and document history in its SQLite database under `$XDG_DATA_HOME/zathura`. Saved document settings can take precedence over opening defaults. Turning off **Remember position** opens at the first page and keeps the database available for bookmarks.

Dark mode keeps the original hue and requests original image colors. Vector diagrams and some mixed content can still change. Toggle back when color accuracy matters.

| Dark reading | Saved PDF reopened in Zathura |
| --- | --- |
| ![Dark page with an embedded image](screenshots/pdf-dark.png) | ![Saved annotations rendered by MuPDF](screenshots/pdf-saved.png) |

## Editing

| Shortcut | Action |
| --- | --- |
| H | Drag across text to highlight, or drag a region on a scan |
| P / E | Draw with the pointer or click an annotation to erase it |
| U / S | Underline or strike selected text |
| T | Click to add a short text note |
| C | Pick a highlight color or the drawing and note color |
| [ / ] | Decrease or increase pen thickness |
| Ctrl+Z / Ctrl+Shift+Z | Undo or redo in this editor session |
| Ctrl+S / Ctrl+Shift+S | Save or Save As |
| Page Up / Page Down | Change the page being edited |
| + / − / 0 | Zoom in, zoom out or fit width |
| Tab | Hide or show the toolbar |
| Esc | Cancel the current stroke, clear the tool, then exit |
| F8 | Return to Zathura, with a prompt for unsaved changes |

The pen accepts GTK primary pointer events, including styluses that report them. Width is fixed per stroke. Hardware pressure is unsupported. The eraser removes whole marks of the five supported types and skips protected annotations and linked discussions. Notes accept up to 160 characters. Scans have no selectable text unless they already contain an OCR layer.

### How saving works

F8 passes only the reader's bus name to `zdwm-pdf-annotate`. The editor reads the local filename and zero-based page from that instance. Zathura does not expose the exact zoom and scroll offset here. The editor starts with its own fit setting. It renders one page at a time, with an eight-million-pixel surface limit and clipped drawing above that limit.

The editor works from a private temporary copy. It converts the displayed coordinates using the crop box, page size and rotation. Saves embed Highlight, Ink, Underline, StrikeOut and FreeText objects with vector appearance streams. Page content stays selectable. Saving rewrites the PDF and requires space for the snapshot, output and recovery copy. Signed, certified, encrypted and signature-field documents are excluded from editing.

The editor locks the destination directory against simultaneous editor saves, validates a staged file, checks for external changes and preserves ordinary file permissions. For each overwrite it saves the prior bytes in `$XDG_STATE_HOME/zdwm/pdf-backups/<timestamp>/original.pdf` alongside a `path` record. Open a copy of that backup to recover a version. Keep this directory private and review disk usage periodically. New files are private. A read-only original opens Save As. Use a fresh filename if another program changed the original. An uncooperative external writer can still race the final filesystem operation.

Zathura's GLib file monitor reloads in-place saves. After Save As, returning opens the saved copy in the initiating reader if it still has the source open. There is no editor daemon.

## Desktop settings

Run `zdwm settings "PDF Reader"`. Choose a registered reader, page layout, dark mode, opening fit, scroll step, position behavior, annotation colors, pen thickness and toolbar visibility. **Reset page** resets this section in the draft. Use **Apply** to save. **Leave system default** stops managing PDF associations and retains the current choice.

![PDF Reader settings in the Control Center](screenshots/pdf-settings.png)

Emerald Midnight, Arctic Frost, Amethyst Dream and Desert Bloom use [the desktop palettes](../themes/palettes.toml). Zathura follows the desktop monospace and Arabic fallback fonts. Color updates use D-Bus without reapplying the layout. The editor follows settings changes while open. Opening defaults apply to new windows.

- Preferences live in `$XDG_CONFIG_HOME/zdwm/config.toml`. A single include in `$XDG_CONFIG_HOME/zathura/zathurarc` loads `../zdwm/generated/zathurarc`. Keep personal overrides below it.
- The installer sets PDF and its MIME aliases in `$XDG_CONFIG_HOME/mimeapps.list`. Yazi continues to use GIO to open local files and its existing previewer for thumbnails. Extract archive members before editing.
- Firefox can use its own viewer. In [Firefox Settings](https://support.mozilla.org/en-US/kb/view-pdf-files-firefox-or-choose-another-viewer), open **General → Files and Applications → Applications**, search for **PDF** and select **Use system default** or **Use Zathura**. The installer leaves Firefox download handlers alone.

### Troubleshooting and removal

Run `zathura --version`, `command -v zdwm-pdf-annotate`, `xdg-mime query default application/pdf`, `gio mime application/pdf` and `zdwm doctor --theme`. Expect one PDF plugin and, by default, `org.pwmt.zathura.desktop`. F8 needs the desktop session bus and the installed command on PATH. Check for conflicting personal mappings. Older viewers without live command support pick up colors on their next launch. Press **R** if a filesystem does not deliver reload events.

For a reversible upgrade use [the migration helper](files.md). The installer also records application originals under `$XDG_STATE_HOME/zdwm/applications`. Run `./uninstall.sh --dry-run` and then `./uninstall.sh` outside the running zdwm session. It removes verified builds and links, restores unchanged managed files, and retains packages, backups and subsequently edited files. Remove the zdwm include manually if you edited that file after installation. XDG defaults are `~/.config`, `~/.local/share` and `~/.local/state`.

### Verification

`make test build` covers generated fixtures, settings, installer upgrades and recovery on Void. `make x11` exercises both readers, F8, keyboard and pointer input, live palette changes and reopening a saved PDF on an isolated display. PDF object tests need the editor dependencies. The images above are captures of generated documents and a disposable installation.
