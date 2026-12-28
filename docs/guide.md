# Control Center and preferences

[Home](../README.md) · [Installation](install.md) · [Architecture](architecture.md)

## First session

Press **Super+C** or run `zdwm settings`. The Overview page reads current resource use, connectivity and desktop health on demand. Use Ctrl+K to find settings. Open a section directly with `zdwm settings Keyboard` or `zdwm settings "Bar & workspaces"`.

Change preferences in the draft. **Apply** shows a review before saving. **Cancel** drops pending changes. Reset page restores the defaults for that page in the draft. Reload if another window has saved an edit. Actions like changing volume, opening a network tool or starting an XBPS transaction are separate from the draft.

| Page | What to try |
| --- | --- |
| Appearance | Choose a theme, preview the wallpaper and set fonts, colors, cursor, opacity and Picom effects. |
| Windows | Compare layouts, change gaps and master size, or add class rules for new windows. Workspace zero in a rule means the current workspace. Monitor −1 leaves placement to dwm. |
| Bar & workspaces | Edit nine space-separated labels. Pin workspace numbers, change the indicator, reorder modules and choose a strftime clock format. |
| Keyboard | Record or enter an X11 binding, filter by group, set custom commands and adjust XKB behavior. |
| Applications | Find launchers, register trusted executable AppImages, set preferred commands and preview single-package XBPS transactions. |
| Startup | Schedule local commands with a delay. Inspect runit status separately from session processes. |
| Display | Use the XRandR menu for mode, rotation and placement. Confirm within 15 seconds. A separate process attempts rollback on timeout or menu failure. DPI affects toolkit scaling. |
| Sound | Read PipeWire levels, adjust volume or mute, and choose a default device. Per-application volume opens pavucontrol if available. |
| Connections | Read Ethernet, Wi-Fi and Bluetooth state. The menus use NetworkManager and BlueZ. Enter Wi-Fi credentials at the nmcli prompt. |
| Notifications | Change Dunst geometry, colors and urgency timeouts. Inspect history or send a test. Enable Dunst in Startup. |
| Terminal | Customize the managed Alacritty launch. Optional Bash settings source the existing bashrc first. |
| Power | Set idle lock and lid policy and check battery controls. The menu confirms disruptive actions. Locking requires a working locker and elogind integration. |
| System | Read OS, package and disk details, inspect the local update index, run Doctor or review session logs. |
| Profiles | Save a selection of preferences, review imported changes, restore snapshots or reset defaults. |

## Themes

```sh
zdwm theme current
zdwm theme apply emerald-midnight
zdwm theme apply arctic-frost
zdwm theme apply amethyst-dream
zdwm theme apply desert-bloom
zdwm theme previous
```

Emerald Midnight is the default. The cards preview color, wallpaper and UI changes inside the editor. Applying a named theme resets its wallpaper, accent and light/dark mode. Independent overrides such as terminal colors are retained. Clear a color field to inherit the palette. To use another image run `zdwm wallpaper "/absolute/path/to/image.png"`. Keep custom files accessible.

Inside a zdwm session the window manager, status, wallpaper and supported effects can update while windows stay open. Menus, the OSD and the lock screen read generated colors when launched. Start a new managed terminal to see terminal settings. GTK, Qt and XDG defaults apply according to each application's support. User settings, sandboxed apps, custom styles and already-running applications can take precedence. Dolphin receives a stylesheet through the default file manager shortcut. Flameshot, CopyQ and other third-party tools control their native interfaces. The greeter is independent.

Startup commands, session environment, toolkit selection, touchpad initialization, lid policy and background service startup options take full effect at the next login. An editor launched outside the session saves for the next login.

## Keyboard and mouse

```sh
zdwm shortcuts
zdwm shortcuts --list
```

The editor and command list use the same actions as dwm. Super is the Windows or logo key. **Super+F** selects floating layout. **Super+Ctrl+F** toggles fullscreen. **Super+N** opens networks and **Super+Shift+N** opens notification history. Satr uses Super+Ctrl+N and Super+Alt+N. Firmware may require Fn to send an F1 or media key. The keyboard page is also available from Super+C.

English US stays first in the key map. Alt+Shift switches Egyptian Arabic. Reassign the previous-layout binding before selecting Super+Space for XKB switching. The validator detects duplicate internal bindings and reserved combinations. Other X clients may still grab a key. Shortcut transfer covers built-in action mappings. Custom commands stay local.

Click a workspace to view it or right-click to toggle its visibility in the current selection. Hold the configured mouse modifier and left-drag a window to move it, right-drag to resize or middle-click to toggle floating. Super+comma and Super+period switch monitors. Add Shift to send the selected client.

## Files and profiles

| Default path | Contents |
| --- | --- |
| `~/.config/zdwm/config.toml` | Version 2 settings, including trusted local commands |
| `~/.config/zdwm/profiles/` | Named portable profiles |
| `~/.config/zdwm/generated` | Link to rendered files, regenerated on apply |
| `~/.local/share/zdwm/` | Installed releases, current and previous links |
| `~/.local/state/zdwm/` | Snapshots under history, locks, source location and session log |

Absolute XDG_CONFIG_HOME, XDG_DATA_HOME and XDG_STATE_HOME override the base directories. Keep the same environment at install and login. The [schema](../zdwm/model.py) lists valid keys, ranges and choices. Back up before manual edits. A save can normalize TOML formatting. The next login or a confirmed `zdwm doctor --fix` regenerates outputs from valid settings.

```sh
zdwm backup
zdwm profile save Study
zdwm profile list
zdwm profile apply Study
zdwm profile export study.toml
zdwm profile import study.toml
zdwm restore
```

Use a new export filename. The CLI imports immediately after validation. The editor lets you review first. Profile files exclude preferred executables, custom commands and startup entries. They can include absolute wallpaper filenames, so review them before sharing and make sure the image exists on the receiving computer. Backups include local values and should remain private.
