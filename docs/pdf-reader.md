# Reading and annotating PDFs

[Home](../README.md) · [Install](install.md) · [Files](files.md)

Open a local PDF in **Zathura (zdwm)** from Yazi, the application launcher or `zdwm-zathura`. Press **F8** and draw on the page. Press **F8** again to continue reading from the same spot. The toolbar disappears and the marks stay visible. An asterisk before the filename means the PDF has unsaved changes.

![A generated notebook in Zathura with an in-place toolbar, pen strokes, text markup and an unsaved note](screenshots/pdf-annotations.png)

## Install or upgrade on Void

Run as your desktop user. Choose the installation or upgrade command that applies to you.

```sh
./install.sh --dry-run
./install.sh --packages
# Existing installation
./install.sh --upgrade --packages
```

The installer builds a private Zathura executable, checks its plugin and publishes it with the desktop release. The distribution executables remain available. New windows opened through the PDF default use `zdwm-zathura.desktop`. Finish work in older windows before reopening those documents with the new reader.

The [build notes](../patches/zathura/README.md) list Void packages, the source pin, offline builds and licensing. Editing uses GTK 4, Python, PyGObject, Pycairo, Poppler GLib and pikepdf. Use one Zathura PDF plugin. The tested backend is `zathura-pdf-mupdf` 2026.12.23.

## Erase part of a stroke

Press **E**, hold the left button and drag. **Partial** is the default. Move across multiple strokes in one pass. Cutting the middle of a stroke leaves two independent fragments. Press **Ctrl+Z** once to restore the whole gesture, or **Ctrl+Shift+Z** to reapply it. A miss leaves history and the PDF unchanged.

- Right-click **Erase** and choose **Partial Eraser** or **Object Eraser**. The mode button also switches between them. Object mode removes whole marks or strokes along the drag.
- The two-tone circle shows the brush footprint. Adjust its diameter with **[** and **]** or the toolbar controls. The range is 2–120 logical screen pixels. Zoom in to work on smaller details. Pen and marker widths are independent.
- Freehand pen and marker strokes split at the cut. Text markup is trimmed in its marked bands. Partial mode leaves notes alone. Use **V** then **Delete** to remove a selected note.

![The circular eraser cuts several strokes and part of a circle in a generated notebook](screenshots/pdf-eraser.png)

## Pin study colors

Select a drawing tool, then click a circle to use its color immediately. The ring marks the active color. Pen starts with red, blue and green. Highlight starts with yellow, mint and pink.

- Click **+** beside the swatches to pin a color. Click the color preview to open the GTK picker, choose a preset or enter a six-digit HEX value including the leading `#`. Adjust opacity and choose **Apply**.
- Right-click a swatch to edit it, remove it or restore the current tool's default colors. Drag a swatch left or right to reorder it. Scroll the color strip horizontally when the row fills up.
- Press **1–9** for the corresponding pin. **C** changes the active color and opacity without adding a pin. Color changes affect subsequent marks. To change an existing mark, select it explicitly with **V** first.
- Use **H** and drag to highlight text or mark a scanned region. Hold **Shift** while dragging with **H** selected to draw a translucent freehand stroke. The highlighter width controls this freehand brush. Text selection follows the glyph bounds. The note width controls its accent stripe.

![Pinned color context menu in the native GTK toolbar](screenshots/pdf-palette.png)

## Keyboard and pointer controls

| Both modes | Action |
| --- | --- |
| F8 | Toggle annotation mode, retaining the view, tools and undo history |
| Ctrl+S | Save pending annotations into the active PDF |
| Ctrl+Shift+S | Save As and continue on the new file |
| Ctrl+R | Toggle dark reading |
| F11 | Toggle fullscreen |
| j / k, wheel | Scroll vertically |
| J / K | Next or previous page |
| gg / G / 12G | First, last or a numbered page |
| + / − / Ctrl+wheel | Zoom in or out |
| = / 150= | Reset zoom or set a percentage |
| r / Alt+r | Rotate the view or just the current page |
| d / D | Toggle facing pages or cycle the first column |
| /, n, N | Search, next match, previous match |
| q / Ctrl+Q | Quit with a check for pending annotations |

| Reading | Action |
| --- | --- |
| s / a | Fit width or fit page |
| Tab / Enter | Toggle the index or follow an entry |
| f | Follow a numbered link |
| `:bmark study` / `:bjump study` | Save or revisit a bookmark |
| Drag across text | Copy to the system clipboard |
| R | Request a reload after an external change |

| Annotating | Action |
| --- | --- |
| P | Draw with a mouse or stylus. One stroke is one undo step |
| H | Drag across text, including multiple lines, or drag a rectangle on a scan |
| U / S | Underline or strike through selectable text |
| T | Click to write or edit a note. Enter applies the text |
| V | Select a mark. Enter edits a selected note |
| E | Switch to the eraser, then drag continuously |
| Delete | Delete the selected mark |
| Shift+drag with Highlight | Draw freehand highlighter ink |
| 1–9 | Choose a pinned color in toolbar order |
| C | Choose a swatch or enter a hex color, adjust opacity and apply |
| [ / ] | Decrease or increase active tool size |
| Ctrl+Z / Ctrl+Shift+Z | Undo or redo |
| Space+drag / middle drag | Pan temporarily |
| Tab | Hide or show the toolbar while editing |
| Escape | Cancel an action, clear a selection or return to reading |

Select a mark before changing its properties. In narrow windows the toolbar uses shortcut letters and tooltips. **Done** has the same effect as F8. A nonempty note becomes a pending annotation when leaving with F8. Escape cancels text entry. No desktop shortcuts change.

## Saving, closing and recovery

Each open document has its own session. Switching modes, navigating and changing themes leave the file untouched. Undoing back to the last successful save clears the asterisk. You can keep editing after saving.

- **Save** embeds standard Highlight, Ink, Underline, StrikeOut and FreeText objects with vector appearances. The source stays selectable. Save As switches the active path and monitor to the new copy. Read-only, shared and multiply linked originals use Save As.
- **Closing or replacing** a document with unsaved annotations opens the prompt with **Save** focused. **Tab** and **Shift+Tab** move the outline and colored fill. **Enter** activates the highlighted action, even when the pointer rests over another button. **Discard** closes without saving. **Cancel**, **Escape** or closing the prompt keeps the document and edits open. A failed save also keeps your edits.
- **Overwriting** uses a directory lock, a staged PDF, syntax and annotation checks, a private backup and atomic replacement. Each overwrite retains `$XDG_STATE_HOME/zdwm/pdf-backups/<timestamp>/original.pdf` and a `path` record. Copy the backup to a new location before restoring it. Review backup disk use periodically.
- **Crash recovery** writes annotation changes to `$XDG_STATE_HOME/zdwm/pdf/recovery/` after a short pause. Separate locks protect concurrent readers. Reopen the same file and choose Restore, Discard or Later. Restore stages edits in memory. Save explicitly to commit them. A crash can lose the latest unflushed input. Recovery restores pending marks and settings. The full undo stack lasts for the open session.
- **External changes** suspend reload while edits are pending. Recovery checks the canonical path, device, inode, size and timestamps. Mismatched records stay private and are never applied automatically. If another writer replaced the file, use Save As with a new name. If it rewrote the pinned input in place, retain the journal and recover the original bytes before attempting a merge.

| Save focused | Discard focused | Cancel focused |
| --- | --- | --- |
| ![Save in green](screenshots/pdf-focus-save.png) | ![Discard in red](screenshots/pdf-focus-discard.png) | ![Cancel in the secondary accent](screenshots/pdf-focus-cancel.png) |

| Dark reading | Saved PDF reopened in MuPDF |
| --- | --- |
| ![Dark page with an embedded image](screenshots/pdf-dark.png) | ![Saved annotations in the reopened document](screenshots/pdf-saved.png) |

## Desktop settings

The reader keeps the last tool, eraser mode and diameter, pin order, colors, widths and opacities in `$XDG_CONFIG_HOME/zdwm/pdf-tools.toml` (normally `~/.config/zdwm/pdf-tools.toml`). Settings are shared across documents when you start a new session. They stay separate from the PDF, theme and crash journals. Changing a tool preference does not create a PDF edit. Explicit pen and highlight defaults in Control Center take effect in new sessions.

Run `zdwm settings "PDF Reader"` for defaults, keyboard help and **Reset page**. Use **Apply** to persist changes. **Leave system default** stops managing PDF associations and retains the current choice.

![PDF Reader settings in the Control Center](screenshots/pdf-settings.png)

- Emerald Midnight, Arctic Frost, Amethyst Dream and Desert Bloom use [the desktop palettes](../themes/palettes.toml). Live color changes preserve the session and existing mark colors. New windows pick up opening defaults. The reader starts with original page colors and uses the desktop monospace and Arabic fallback fonts.
- Preferences live in `$XDG_CONFIG_HOME/zdwm/config.toml`. One include in `$XDG_CONFIG_HOME/zathura/zathurarc` loads `../zdwm/generated/zathurarc`. Keep personal overrides below it. The continuous view uses a six-page render cache. Zathura stores bookmarks and history in `$XDG_DATA_HOME/zathura`.
- The installer manages PDF MIME aliases in `$XDG_CONFIG_HOME/mimeapps.list`. Yazi uses GIO for opening and its usual previewer for thumbnails. Extract archive members before editing.
- In [Firefox Settings](https://support.mozilla.org/en-US/kb/view-pdf-files-firefox-or-choose-another-viewer), go to **General → Files and Applications → Applications**, search for **PDF** and choose **Use system default** to hand downloads to the desktop reader.

## Limits and troubleshooting

- Run `zdwm-zathura --version`, `xdg-mime query default application/pdf`, `gio mime application/pdf` and `zdwm doctor --theme`. Expect the zdwm native build, one PDF plugin and, by default, `zdwm-zathura.desktop`. Check that `~/.local/bin` is on PATH. Remove any personal F8 mapping that runs the retired editor.
- Editing requires a local, unencrypted PDF without signatures, signature fields or certification restrictions. Protected annotations and linked discussions are excluded. The eraser edits supported PDF annotations, including previously saved Ink. It cannot remove flattened marks, page graphics or unsupported drawing types. Imported custom appearances may change when edited. Pressure is preserved for strokes with saved samples. Scans require an OCR layer for text markup. Notes accept up to 160 characters. Hardware pressure depends on the GTK input device and driver.
- Use Ctrl+S or Ctrl+Shift+S for annotations. Reopen the saved PDF before printing or using upstream export commands that read the original backend document. Dark mode can change some vector and mixed content.
- The first edit initializes Python and checks the PDF. A heavily annotated page can take longer to prepare for its first eraser gesture. Saves rewrite the document and need space for the output and backup. The directory lock coordinates zdwm writers. An unrelated process can still race the final file operation.

## Rollback and removal

Finish editing first. Run `./install.sh --rollback` to reactivate the previous verified build. For removal, run `./uninstall.sh --dry-run` and then `./uninstall.sh` outside the running zdwm session. The installer removes verified builds and links, restores unchanged managed files from `$XDG_STATE_HOME/zdwm/applications` and retains later user edits, backups and shared packages. Check the PDF association manually if you subsequently edited `mimeapps.list`. XDG defaults are `~/.config`, `~/.local/share` and `~/.local/state`.
