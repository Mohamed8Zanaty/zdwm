![zdwm](assets/banner.svg)

# zdwm

[![Checks](https://github.com/Mohamed8Zanaty/zdwm/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/Mohamed8Zanaty/zdwm/actions/workflows/checks.yml)
[Installation](#installation) · [Shortcuts](#shortcuts) · [Settings](#configuration) · [Recovery](#upgrade-and-rollback) · [License](LICENSE)

zdwm is a keyboard-driven X11 desktop for Void Linux. It combines a customized dwm with a settings editor, a status bar and applications that share a color palette. Change layouts, gaps, shortcuts, keyboard languages and themes while the desktop runs. Close the Control Center when you finish.

![Emerald Midnight desktop and Appearance settings](docs/screenshots/desktop.png)

## What's new in 3.0.0

- **Session and file picker.** The supervisor waits for child exits, settings changes and deadlines. The Yazi portal backend starts on demand and can exit after 60 idle seconds when D-Bus can reactivate it. Pending dialogs keep it alive.
- **Native status and media controls.** The Rust process `zdwmd` reads desktop events, publishes the bar and draws volume, microphone and brightness feedback with Cairo and Pango. dwm sends media commands directly to the session socket. A Python fallback covers native startup failures.
- **Video and audio.** MPV gains themed playback controls, seek previews and picture-in-picture. The new GTK 4 application **zdown** downloads selected videos or playlist entries and can open the results in MPV or Yazi.
- **Installation and login.** The installer builds both Rust executables, keeps a verified previous desktop build and consolidates known duplicate session entries under one stable login ID.

In a 30-second warm sample on one x86_64 laptop, the status process used about 6 MiB of proportional memory, down from 21 MiB. The measured session processes together used about 28 MiB, down from 44 MiB. These figures exclude the compositor, audio servers, session bus and user applications. CPU use depends on enabled modules and event frequency.

## Installation

Use **Void Linux x86_64 glibc** with a working Xorg setup, D-Bus and elogind. Start from an updated system with working XBPS repositories. You need a regular desktop account, access to sudo for system packages and an internet connection for Cargo and upstream sources. The build uses Python 3.12+, a current stable Rust toolchain, a C/C++ toolchain and GTK 4.18+.

```sh
sudo xbps-install -S git python3
git clone https://github.com/Mohamed8Zanaty/zdwm.git
cd zdwm
./install.sh --dry-run
./install.sh --packages --session-entry
```

Run the installer as your **desktop user**. Review the XBPS transaction before accepting it. The installer stages a private PDF reader, builds the customized Xournal++ launcher target and installs the desktop under your home directory. The first build takes longer than upgrades. Application settings are backed up before integration.

| Installation choice | Command |
| --- | --- |
| Standard desktop with Control Center, no requested system entry | `./install.sh --packages` and decline the session prompt |
| Include available optional desktop tools, fonts and icons | `./install.sh --full --packages --session-entry` |
| Omit the PySide6 editor | `./install.sh --minimal --packages` |
| Install zdown separately | `./install.sh --zdown-only --packages` |
| Build without activating a desktop release | `./install.sh --build-only` |

**SDDM and other display managers.** Choose **zdwm** at your next login. The shared entry at `/usr/share/xsessions/zanaty-dwm.desktop` points to the installing account's launcher. Keep a working alternative session. On a shared machine, use per-user startx configuration if accounts need different installations.

**startx.** Back up `~/.xinitrc`, retain your initialization commands and use this as its last line.

```sh
exec "$HOME/.local/bin/zdwm" session
```

Add `$HOME/.local/bin` to your shell's PATH if necessary. Run `zdwm doctor`, then open **Super+C**. Check locking and unlocking before relying on suspend or lid actions. The installer leaves runit services and display manager themes under your control.

## Applications

| Application | How to use it |
| --- | --- |
| Control Center | `zdwm settings` edits preferences and previews changes. `zdwm shortcuts --list` shows the active key map. |
| Kitty and Yazi | `zdwm-files` opens the managed terminal file manager. Use tabs, places, previews, archive actions, mounted drives and Open With. Standalone Yazi settings stay separate. |
| File picker | Portal-aware applications can use a floating Yazi dialog. Space marks items, Ctrl+Enter confirms and Esc cancels. Use `zdwm picker restore` for graphical dialogs or `zdwm picker enable` to switch back. Sign in again and reopen affected applications. |
| MPV | Right-click opens the uosc menu. Alt+P toggles picture-in-picture. thumbfast provides seek previews, MPRIS connects playback to the bar, and the player supports Arabic subtitle styling. |
| zdown | Paste an authorized YouTube video, Shorts or playlist URL and choose Fetch. Select entries, a resolution, MP4, WebM, MP3 or M4A and a destination. Downloads run sequentially. Pause, resume, cancel or retry failed items. yt-dlp uses QuickJS and FFmpeg. |
| Xournal++ | `zdwm-xournal` opens a private build with single-color toolbar swatches. It shares native preferences and keeps the distribution binary available. |
| Zathura | `zdwm-zathura file.pdf` opens the private reader with annotation tools, brush presets, selection, highlighting, erasing and save controls. Keep exactly one PDF backend installed. |

![Native Zathura annotation tools](docs/screenshots/pdf-annotations.png)

[File manager keys](docs/files.md) · [Picker keys and compatibility](docs/picker.md) · [PDF reader guide](docs/pdf-reader.md) · [Application settings and backups](docs/install.md#application-settings)

## Configuration

Open **Super+C** or use the CLI. The four palettes are **Emerald Midnight**, **Arctic Frost**, **Amethyst Dream** and **Desert Bloom**. They coordinate dwm, the bar, terminal, launcher, notifications and supported applications. Toolkit overrides and custom application settings can take precedence.

```sh
zdwm theme list
zdwm theme apply arctic-frost
zdwm theme previous
zdwm wallpaper "$HOME/Pictures/wallpaper.jpg"
zdwm profile save Work
zdwm profile apply Work
zdwm profile export "$HOME/zdwm-profile.toml"
zdwm doctor --theme
```

| Default location | Contents |
| --- | --- |
| `~/.config/zdwm/config.toml` | Desktop preferences, rules, commands and shortcuts |
| `~/.config/zdwm/generated/` | Generated application configuration, replaced on Apply |
| `~/.config/zdown/preferences.json` | Download location and format preferences |
| `~/.local/share/zdwm/` | Verified builds, current and previous release links |
| `~/.local/state/zdwm/` | Session log, settings history and integration backups |

The desktop honors XDG configuration, data and state directories. Edit preferences through the Control Center or back up the TOML before editing it directly. See the [settings guide](docs/guide.md).

## Shortcuts

Super is the Windows or Command key. These are the desktop defaults. Existing custom bindings take precedence over the suggested zdown key. Satr, Firefox, VSCodium and some panel actions require separately installed applications. Change launch commands and key assignments in the Control Center.

### Applications

| Keys | Action |
| --- | --- |
| Super+C | Control Center |
| Super+Enter | Terminal |
| Super+D | Application launcher |
| Super+R | Run command |
| Super+E | File manager |
| Super+W | Web browser |
| Super+V | Text editor |
| Super+Ctrl+N | Satr quick capture |
| Super+Alt+N | Satr notebook |
| Super+Shift+D | zdown, when available at installation |

### Desktop

| Keys | Action |
| --- | --- |
| Super+P | Displays |
| Super+Shift+W | Wallpaper picker |
| Super+F1 | Keyboard shortcuts |
| Super+Shift+N | Notification history |
| Super+A | Quick settings |
| Super+Shift+B | Bluetooth |
| Super+N | Wi-Fi networks |
| Super+Shift+V | Clipboard history |
| Super+X | Power menu |
| Super+Shift+L | Lock screen |
| Super+Shift+Q | Confirm logout |
| Print | Screenshot region |
| Shift+Print | Full screenshot |
| Super+Shift+S | Screenshot selection |
| Super+B | Toggle bar |

### Media

| Keys | Action |
| --- | --- |
| XF86AudioRaiseVolume | Raise volume |
| XF86AudioLowerVolume | Lower volume |
| XF86AudioMute | Mute speakers |
| XF86AudioMicMute | Mute microphone |
| XF86MonBrightnessUp | Raise brightness |
| XF86MonBrightnessDown | Lower brightness |
| XF86AudioPlay | Play or pause |
| XF86AudioNext | Next track |
| XF86AudioPrev | Previous track |

### Windows

| Keys | Action |
| --- | --- |
| Alt+Tab | Window switcher |
| Super+S | Scratchpad |
| Super+J | Focus next |
| Super+K | Focus previous |
| Super+I | More masters |
| Super+O | Fewer masters |
| Super+H | Shrink master area |
| Super+L | Expand master area |
| Super+Shift+Enter | Promote to master |
| Super+Q | Close window |
| Super+T | Tile |
| Super+F | Floating layout |
| Super+M | Monocle |
| Super+Space | Previous layout |
| Super+Shift+Space | Toggle floating |
| Super+Ctrl+F | Toggle fullscreen |
| Super+, | Previous monitor |
| Super+. | Next monitor |
| Super+Shift+, | Send to previous monitor |
| Super+Shift+. | Send to next monitor |

### Workspaces

| Keys | Action |
| --- | --- |
| Super+Tab | Previous selection |
| Super+0 | View all workspaces |
| Super+Shift+0 | Pin on all workspaces |
| Super+1–9 | View 1–9 |
| Super+Shift+1–9 | Move to 1–9 |
| Super+Ctrl+1–9 | Toggle view 1–9 |
| Super+Ctrl+Shift+1–9 | Toggle membership 1–9 |

### Mouse controls

| Gesture | Action |
| --- | --- |
| Super+left drag / right drag | Move / resize a window |
| Super+middle click | Toggle floating |
| Scroll on volume / brightness | Change volume / brightness |
| Right-click volume / music / bell | Mute / play or pause / toggle quiet mode |
| Scroll on music | Previous / next track |
| Click keyboard indicator | Switch keyboard group |

## Upgrade and rollback

From a clean checkout, save your preferences before upgrading. Preserve any local source edits separately.

```sh
zdwm backup
git pull --ff-only
./install.sh --upgrade --packages
```

The session supervisor keeps using the build it started with. Sign out normally when ready to load the new session and dwm. Add `--session-entry` during an upgrade to migrate recognized login entries. The installer retains unfamiliar files for manual review.

- Run `./install.sh --rollback` to switch back to the previous verified desktop build.
- Run `zdwm restore` to restore a settings snapshot. Binary rollback and preference recovery are independent.
- From another session, review `./uninstall.sh --dry-run` before running `./uninstall.sh`. Add `--session-entry` to remove a matching, receipted system entry. Packages, personal settings and the private Xournal++ build remain available.

## Troubleshooting and limitations

| Symptom | What to check |
| --- | --- |
| No login option or login returns to the greeter | Verify the launcher path in the shared session file, Xorg and D-Bus. Read `~/.local/state/zdwm/session.log`. Avoid creating a second session file. |
| Missing command, key or theme | Run `zdwm doctor`, `zdwm shortcuts --list` and `zdwm doctor --theme`. Review `zdwm doctor --fix` before regenerating settings. |
| Build stops | Check XBPS indexes, free space, Cargo and network access. The private reader uses a pinned upstream source. A newer Xournal++ release may need a matching toolbar patch. |
| No sound, brightness feedback or network status | Check PipeWire/WirePlumber or PulseAudio, backlight permissions, NetworkManager and the session bus. Hardware support varies. |
| A graphical dialog appears instead of Yazi | Check the application's portal support, run `zdwm picker enable` and start a new login session. |
| YouTube extraction or resume fails | Check the URL, availability, yt-dlp, EJS, QuickJS and FFmpeg. Formats and partial resume depend on the source. Access restrictions still apply. |

zdwm targets X11. It does not provide a Wayland compositor. The GTK portal handles file chooser fallback. Applications using the Screenshot or ScreenCast portal need a separate compatible provider. Physical media keys, mixed-DPI displays, device switching and suspend behavior depend on the host. See [installation and recovery](docs/install.md), [architecture](docs/architecture.md) and the [changelog](CHANGELOG.md).

## Development

Run `make check` for Python, Rust, shell and desktop entry checks. `make test` adds installation lifecycle tests. `make x11` runs the desktop, PDF and picker suites on private Xvfb displays. These checks require the relevant build and test dependencies. See [contributing](CONTRIBUTING.md).
