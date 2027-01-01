# Native Zathura integration

This is an altered build of [Zathura 2026.12.22](https://pwmt.org/projects/zathura/). The installer downloads the upstream archive and checks the SHA-256 in [pdf_build.py](../../zdwm/pdf_build.py) against the pin taken from Void's revision 1 recipe. The [patch](2026.12.22/native.patch) applies with zero fuzz. The two additional files contain the zdwm bridge. The build keeps the upstream plugin ABI and uses the existing distribution plugin.

## Build on Void Linux

Use `./install.sh --dry-run` to inspect missing packages. Run `./install.sh --packages` for a fresh install or `./install.sh --upgrade --packages` for an existing desktop. Only the XBPS transaction requires elevated privileges.

- Required build tools include a C23 compiler, pkg-config, patch, tar, xz, gettext, Meson, Ninja and GLib resource tools.
- Development packages include `girara-devel`, `gtk4-devel`, `libglib-devel`, `json-glib-devel`, `file-devel`, `xxHash-devel`, `sqlite-devel`, `texlive-devel` for SyncTeX, `python3-devel` (3.12+), `python3-gobject-devel` and `python3-cairo-devel`.
- Runtime dependencies include GTK 4.18+, Girara 2026.07.07+, Zathura with one compatible PDF plugin, `python3-gobject`, `python3-cairo`, `poppler-glib` and `python3-pikepdf`. Void's MuPDF plugin 2026.12.23 was used for verification. A Poppler viewer plugin needs separate compatibility testing.

Run `make build` on Void for a staged build. To use an offline source archive set `ZDWM_ZATHURA_SOURCE` to its absolute path. Downloads are cached under `$XDG_CACHE_HOME/zdwm` and checked before extraction. A matching verified release can supply the existing binary. A changed bridge, patch, build recipe or Python ABI causes a rebuild. Meson stages only the tagged reader executable. The installer verifies the plugin and stores the binary and upstream license in the release's `libexec` directory. The distribution reader and sandbox binary stay intact.

## Design

- Girara's existing GtkOverlay holds the toolbar, inline note and color controls. A capture controller handles shortcuts in the document view. Page picking uses GTK coordinates and Zathura's own inverse rotation and scale. The page draw callback paints marks in the same Cairo transform as the document.
- The [GTK session](../../zdwm/pdf_editor.py) loads on first edit or recovery using isolated embedded Python. The reader's renderer and page cache stay in charge. Poppler supplies text selection. Removing a mark already rendered into a page filters that page's annotation array for the same viewer plugin.
- The [document model](../../zdwm/pdf_document.py) pins the input inode and tracks reversible changes. Saving updates the filename, hash, status and file monitor without replacing the view. The [journal](../../zdwm/pdf_recovery.py) records changes relative to the last saved arrays, debounced for 350 ms with a two-second deadline during continuous editing.
- The close guard covers quit, WM close, file chooser, drag and drop, commands and D-Bus replacement. File notifications bypass dirty sessions. There is no annotation daemon.

For updates, check Void's source checksum and plugin ABI, rebase the small patch on the new archive and update the version directory and pin together. Run `make test build` and `make x11` on Void. The latter uses Xvfb, GTK 3 screen capture for tests, xdotool and a private session bus. It checks window identity, viewport pixels, embedded objects, recovery, replacement and desktop integration. See the [reader guide](../../docs/pdf-reader.md) for rollback.

## Erasing and brush settings

The bridge passes the page widget scale and Shift state alongside the existing pointer coordinates. The synchronous render path uses the same rotation and overlay callback as cached pages. This keeps fragments visible when removing a mark baked into the renderer's page surface.

- [Eraser geometry](../../zdwm/pdf_eraser.py) intersects each candidate segment with the swept brush, including stroke width and reported pressure. Partial mode keeps the remaining runs as standard Ink. Markup uses PDF quadrilaterals. A gesture records only changed positions and marks for undo.
- A hit on embedded ink temporarily moves editable marks on that page into the preview. Untouched appearance streams return on release. Standard vector appearance streams carry stroke shape. An optional pressure array allows further editing of variable-width strokes.
- [Toolbar controls](../../zdwm/pdf_toolbar.py) use native GTK widgets inside the overlay. [Tool preferences](../../zdwm/pdf_preferences.py) use locked, atomic TOML updates through the existing settings infrastructure. The installer includes these modules automatically and the bridge fingerprint triggers a rebuild.

## Licensing

[Zathura](2026.12.22/Zathura.LICENSE) and Girara use the Zlib license. Preserve upstream copyright and license notices and identify the altered build. The bridge is Zlib-licensed. The repository contains no upstream PDF engine binaries. Local builds use separately packaged components including MuPDF (AGPL-3.0-only), Poppler (GPL), PyGObject (LGPL), Pycairo (LGPL/MPL) and pikepdf (MPL-2.0). Their licenses continue to apply. Review the corresponding source and redistribution obligations before distributing combined binaries.
