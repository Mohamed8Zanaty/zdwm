![zdwm logo and mountain landscape](assets/banner.svg)

# zdwm

[![Checks](https://github.com/Mohamed8Zanaty/zdwm/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/Mohamed8Zanaty/zdwm/actions/workflows/checks.yml)
[![Void Linux](https://img.shields.io/badge/Void_Linux-X11-478061)](https://voidlinux.org/)
[![License](https://img.shields.io/badge/license-MIT-286454)](LICENSE)

A keyboard-driven X11 desktop for Void Linux. Keep dwm's tiling workflow and adjust the bar, gaps, shortcuts and colors in **zdwm Control Center**. The desktop keeps running when you close the editor.

## Release v2.4.1

When you close a PDF with unsaved annotations, **Save** has initial focus. The outline and colored fill follow the action that **Enter** will activate. [See the three focus states](docs/pdf-reader.md#saving-closing-and-recovery).

Press **F8** in **Zathura (zdwm)** to draw on the page. Pick a pinned color with a click or **1–9**. Press **E** and drag to erase part of a handwritten stroke. **Ctrl+Z** restores the entire gesture. Switch back to reading with **F8** and save when ready with **Ctrl+S**. Pending edits have private crash recovery.

See [PDF reading and editing](docs/pdf-reader.md), [file picker](docs/picker.md) and [changelog](CHANGELOG.md).

![Editing a generated PDF with the Emerald Midnight palette](docs/screenshots/pdf-annotations.png)

## Install

Start with a working Void X11 system, Git and Python 3.11 or newer. Run as your desktop user.

```sh
git clone https://github.com/Mohamed8Zanaty/zdwm.git
cd zdwm
./install.sh
```

Review the XBPS package prompt and accept the optional system session entry if your display manager needs it. Choose **zdwm** at your next login and press **Super+C**. For startx, use `exec "$HOME/.local/bin/zdwm" session` as the final command in your X startup script.

The installer [backs up and connects application settings](docs/install.md#application-settings) including Bash, Kitty, Yazi and enabled toolkits. Try `./install.sh --dry-run` first to inspect dependencies. Use `--minimal` for the CLI desktop, `--with-control-center` to include the editor or `--full` to offer optional integrations. [Installation, migration and recovery](docs/install.md)

![zdwm on X11 with the Appearance editor, Emerald Midnight wallpaper and compact bar](docs/screenshots/desktop.png)

## Daily use

- Tile, float or maximize a stack in monocle. Set per-workspace layouts and window rules, or leave every new application on the current workspace.
- Keep workspace 1, the selected workspace and occupied workspaces in view. Rounded numbered indicators hide the remaining empty spaces.
- Switch between English and Egyptian Arabic with Alt+Shift. The bar uses Pango for mixed-direction titles.
- Follow the default audio output in the bar. Scroll for volume or right-click to mute.
- Open Bash directly at the prompt. Turn on **Show Fastfetch on startup** in Terminal to opt in.
- Search settings with Ctrl+K. Preview a theme, review the changes and apply them without rebuilding dwm.
- Save named profiles and restore earlier settings from automatic snapshots. Use native tools for PipeWire, NetworkManager, BlueZ, XBPS and runit status.

| Window layout | Shortcut editor |
| --- | --- |
| ![Layout preview and spacing](docs/screenshots/Windows.png) | ![Keyboard controls](docs/screenshots/Keyboard.png) |

## Files and terminal

**Super+E** opens Yazi in a dedicated Kitty window. **Super+Enter** opens Bash in Kitty. Both follow the desktop palette, including Emerald Midnight. Adjust the font, cursor, opacity, scrollback and clipboard in **Terminal**. In **File Manager**, switch back to an installed Dolphin, edit places, change the pane layout or enable tab restoration.

Applications using the XDG FileChooser portal open a separate floating Yazi picker. Log in again after upgrading, then use `zdwm settings "File Picker"` to adjust the dialog or test it. **Esc** cancels and **Ctrl+Enter** confirms. Run `zdwm picker restore` to return to graphical dialogs. [File picker shortcuts and application support](docs/picker.md)

- Use **Ctrl+T** and **Ctrl+Tab** to navigate independent tabs. A tenth folder opens another window. **F3** toggles previews, **F9** opens places and **F10** shows drives.
- Press **Enter** on a ZIP, navigate inside, mark items with **Tab** and queue them with **Ctrl+Y**. Switch tabs and use **Ctrl+V** to extract just those entries. **Ctrl+E** chooses a destination directly. **F8** creates an archive.
- On an existing installation, run `./install.sh --upgrade --dry-run`, then `python3 -B scripts/migration.py upgrade` for a reversible upgrade. Keep the printed backup path. Check `xdg-mime query default inode/directory` and `zdwm doctor --theme` if folders open in the wrong application.

The installer checks Kitty, Yazi, 7-Zip, libarchive, fzf, preview, search and device tools. [Dependencies, all file shortcuts, themes and troubleshooting](docs/files.md) · [Rollback and optional Dolphin removal](docs/files.md#recovery-and-optional-cleanup)

## Themes

| Emerald Midnight | Arctic Frost |
| --- | --- |
| ![Deep green ridges](docs/screenshots/emerald-midnight.png) | ![Blue alpine peaks](docs/screenshots/arctic-frost.png) |
| **Amethyst Dream** | **Desert Bloom** |
| ![Purple hills](docs/screenshots/amethyst-dream.png) | ![Warm light dunes](docs/screenshots/desert-bloom.png) |

Captured in a private Xvfb test session with the real window manager, status process and PySide6 editor. The screenshots use a short module list and enable window titles.

```sh
zdwm settings Appearance
zdwm theme list
zdwm theme apply arctic-frost
zdwm theme previous
zdwm doctor --theme
```

Choose a theme to load its wallpaper, automatic color mode and accent. Change individual overrides after choosing. Applications can retain their own color preferences. [Themes, profiles and configuration](docs/guide.md)

## Default keys

| Keys | Action |
| --- | --- |
| Super+C · Super+F1 | Control Center · Shortcut editor |
| Super+Enter · Super+D · Super+R | Kitty · Applications · Run |
| Super+E | File manager (Yazi by default) |
| Super+J / K · Super+H / L | Focus next / previous · Adjust master width |
| Super+T / F / M | Tile / Floating / Monocle |
| Super+Shift+Space · Super+Ctrl+F | Float one window · Fullscreen |
| Super+1–9 · Super+Shift+1–9 | View a workspace · Move a window |
| Super+N · Super+Shift+N | Wi-Fi · Notification history |
| Super+Ctrl+N · Super+Alt+N | Satr capture · Satr notebook, when installed |
| Super+B · Super+A · Super+X | Toggle bar · Quick settings · Power menu |
| Super+Shift+L · Super+Q | Lock · Close focused window |

Run `zdwm shortcuts --list` for the current bindings including local changes.

## Manage the installation

```sh
zdwm doctor
zdwm backup
zdwm update
```

The installer keeps preferences in `~/.config/zdwm/config.toml` and builds under `~/.local/share/zdwm/releases` by default. A new binary takes effect at the next login. Use `zdwm restore` for settings or `./install.sh --rollback` for the previous build. Remove the installed links and verified builds from another session with `./uninstall.sh`. [Troubleshooting and removal](docs/install.md#troubleshooting)

## Source

| Path | Purpose |
| --- | --- |
| [dwm](dwm/) | C window manager, bar and X11 event handling |
| [zdwm](zdwm/) · [bin](bin/) | Preferences, editor, CLI, installer and session |
| [themes](themes/) · [wallpapers](wallpapers/) | Semantic palettes and original SVG landscapes |
| [scripts](scripts/) · [config](config/) | Hardware helpers, templates and v1 compatibility |
| [tests](tests/) | Configuration, installation and nested X11 checks |

Read the [architecture](docs/architecture.md), [audit](docs/audit.md), [changelog](CHANGELOG.md) and [contributing guide](CONTRIBUTING.md). See [security reporting](SECURITY.md) for sensitive issues.

Built on [dwm](https://dwm.suckless.org/) by the suckless community. Rofi supplies the menus, with [dmenu](https://tools.suckless.org/dmenu/) as a launcher fallback. Both are external programs. Original zdwm contributions use the [MIT license](LICENSE). The [upstream dwm notices](dwm/LICENSE) are preserved.


## Xournal++

The installer installs native Xournal++ and attempts a private single-color toolbar build. Run `zdwm-xournal` to launch it. Existing private builds are retained. Build dependencies may require interactive approval. The launcher falls back to native Xournal++ if the private build is unavailable.

The application launcher uses the private Xournal++ build when available. Existing custom desktop entries are retained.
