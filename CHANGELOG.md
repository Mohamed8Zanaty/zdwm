# Changelog

## [3.0.0] - 2027-01-02

- Move status updates, media controls and the on-screen display to zdwmd. Keep the Python fallback and prevent competing bar publishers.
- Use event-driven session supervision, defer imports and retire the picker backend after idle periods when D-Bus activation is available.
- Add zdown, a GTK 4 video and playlist downloader with selectable entries, resumable transfers, progress and MPV/Yazi actions. Assign Super+Shift+D when free.
- Integrate MPV with uosc, thumbfast, MPRIS, picture-in-picture, subtitle fonts and desktop colors. Build the Xournal++ single-color toolbar variant alongside native Xournal++.
- Check Rust, GTK and application build dependencies before installation. Verify both locked Rust builds and retain managed rollback.
- Preserve the historical display manager ID and consolidate recognized duplicate X11 sessions. Back up replaced entries and check ownership before removal.

## [2.4.1] - 2027-01-02

- Give Save initial focus when closing a PDF with unsaved annotations. Only the focused action has a colored fill and outline, even when the pointer hovers over a different button.

## [2.4.0] - 2027-01-01

- Drag to erase parts of handwriting or complete objects in the original Zathura view. Each gesture has one undo step.
- Pin, reorder and select colors per tool. Save brush preferences across documents and sessions.
- Add freehand highlighting with Shift+drag and keep surviving vectors editable after saving.
- Draw pending annotations on synchronous page refreshes as well as cached renders.

## [2.3.0] - 2027-01-01

- Embed annotation controls and page drawing in the original Zathura window.
- Keep pending marks and undo history between F8 toggles, with explicit saving and a close guard.
- Add per-document crash recovery, editable notes, selection, color and opacity controls.
- Build the pinned reader separately on Void and verify the installed workflow on isolated X11 displays.

## [2.2.0] - 2027-01-01

- Integrate Zathura with the four desktop palettes, XDG defaults and Yazi.
- Add a PDF Reader page in the Control Center and an F8 editor for embedded annotations.
- Validate saves and retain private recovery copies before overwriting a PDF.
- Test annotation placement, document preservation and the multi-window X11 workflow.

## [2.1.0] - 2026-12-30

- Integrate Kitty and Yazi with the desktop.
- Add tab navigation and selective archive extraction.
- Add a floating Yazi XDG FileChooser picker and Open With integration.
- Extend installer, migration, configuration and integration tests.


## Unreleased

- Open [Yazi in Kitty](docs/files.md) with Super+E. Add a themed tab strip, previews, bookmarks, drive actions and selective archive extraction.
- Add File Manager preferences, extend Terminal settings and provide a reversible installer upgrade. Keep Dolphin available as an optional fallback.

## 2.0.1

- Give zdwm menus, status alerts and media overlays a shared JetBrains Mono type scale with Fira Code fallback. Preview the resolved family in **Appearance → Typography**, adjust size and weight, or reset popup settings independently of the desktop theme.
- Probe the audio server at login and follow default sink events, including mute, device changes, boosted volume and late startup. Share the PipeWire and Pulse controls across the bar, mixer and overlays.
- Use Picom 13 GLX for continuous rounded X11 borders, keep ARGB borders opaque and protect fullscreen geometry.
- Connect Alacritty, the Zanaty Starship prompt, GTK, Qt, KDE and the marked VSCodium color block to the selected palette. Add private file backups, rollback, Apply details and `zdwm doctor --theme`.
- Default **Terminal → Show Fastfetch on startup** to off. Keep the manual command and its configuration.
- Exercise theme cycling, Alacritty IPC, composited corner pixels, fullscreen and interactive shell startup in the test suite.

## 2.0.0

- Renamed the desktop to zdwm and added a PySide6 Control Center and CLI.
- Added runtime dwm preferences, editable bindings, XKB checks and Arabic title shaping.
- Added Emerald Midnight, Arctic Frost, Amethyst Dream and Desert Bloom, each with an original wallpaper.
- Added versioned TOML, snapshots, portable profiles and validated rollback.
- Moved installation to staged per-user builds. Preserved a bridge for v1 session entries.
- Added isolated X11 and installation tests. See the [audit](docs/audit.md) and [migration guide](docs/install.md#migration-from-zanaty-dwm).

## 1.0.0

Original Zanaty DWM Emerald Edition. The original tag and release remain available.
