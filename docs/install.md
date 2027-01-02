# Install, migrate and recover

[Home](../README.md) · [Settings](guide.md) · [Audit](audit.md)

## Before installation

Use a regular account on Void Linux with a working Xorg server, a session bus, Bash, Git and Python 3.12+. Check that your XBPS indexes are usable. The installer checks the OS, architecture, headers, programs and Python imports before building. Only x86_64 glibc has been exercised locally.

```sh
git clone https://github.com/Mohamed8Zanaty/zdwm.git
cd zdwm
./install.sh --dry-run
./install.sh
```

The default includes the Control Center. Respond to the dependency prompt or use `./install.sh --packages` for an interactive XBPS transaction. If your system does not use sudo, ask your administrator to install the packages listed by the dry run. Rerun the installer as yourself.

| Option | Result |
| --- | --- |
| `--zdown-only` | Install the standalone zdown binary, launcher and icon without switching desktop builds |
| `--minimal` | Build the desktop without requiring PySide6 or installing an editor launcher |
| `--with-control-center` | Require the editor even with the minimal option |
| `--full` | Offer the available optional packages too |
| `--session-entry` | Request the shared display manager entry via sudo |
| `--upgrade` | Rebuild from this tree with the installed editor selection |
| `--rollback` | Reactivate the previous verified build when available |
| `--build-only` | Compile a disposable build without publishing it |

### Dependencies

The exact checks live in [dependencies.py](../zdwm/dependencies.py) and [install.py](../zdwm/install.py).

- Both zdwmd and zdown build with stable Rust and Cargo using committed lockfiles. Install GTK 4, GLib and XRandR development headers. The native bar runs a headless self-test before publication.
- zdown uses yt-dlp with EJS and QuickJS, FFmpeg, curl, libnotify, MPV and Yazi. MPV loads uosc, MPRIS and a checksum-verified thumbfast script. The private Xournal++ build uses the matching upstream source tag, CMake and Ninja and retains the system binary.
- Build tools include a C toolchain, make, pkg-config, the X11, Xft, Xinerama, XI, Xrender, Xext, Fontconfig, FreeType and Pango development headers. Install `base-devel` for a basic toolchain.
- [PDF reading and editing](pdf-reader.md#install-or-upgrade-on-void) uses a [pinned private Zathura build](../patches/zathura/README.md) with GTK 4, Girara, one PDF plugin, embedded Python 3.12+, Poppler GLib, PyGObject, Pycairo and pikepdf. The installer checks build dependencies, verifies the source archive and installs the native reader alongside the distribution version.
- The shared backend needs `python3-tomli-w`. The editor uses Void's split `python3-pyside6-widgets` package.
- The standard session expects Xorg, D-Bus, elogind, Rofi, Kitty, Yazi, feh, xprop, setxkbmap, xsetroot, xset, flock, xss-lock and i3lock or i3lock-color. Enable the services required by your existing Void setup. zdwm leaves runit service links alone.
- Picom, Dunst, xsettingsd, qt5ct, qt6ct, Papirus, CopyQ, Flameshot, NetworkManager, BlueZ, PipeWire, WirePlumber, brightnessctl and playerctl add integrations. Individual tools may also use GObject bindings, pavucontrol, numlockx, redshift or a power profile provider.
- Select installed fonts in Appearance and Bar. Noto Sans, Noto Sans Arabic and a monospace Nerd Font are recommended. A symbols package alone does not install JetBrains Mono. Set your preferred applications if Firefox, VSCodium or mpv are absent.
- For [popup typography](guide.md#popup-typography), use [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono/releases) or its Nerd Font edition. The full installer checks for missing fonts and offers available XBPS packages, including `font-firacode`. You can also put the JetBrains Mono TTF files in `~/.local/share/fonts/` and run `fc-cache`. Reopen the Control Center and check `zdwm doctor --theme`.

See [Files and terminal](files.md) for the XBPS package list, the reversible upgrade and the separate per-user installation option.

## Application settings

Before applying changes, zdwm saves the prior bytes and permissions of affected application files under `$XDG_STATE_HOME/zdwm/applications/` (normally `~/.local/state/zdwm/applications/`). Keep these backups private. Uninstall restores files that still match the recorded versions and leaves subsequent outside edits alone.

- Kitty includes the stable zdwm profile before your local settings. The Files launcher also loads the current file palette and the managed Yazi configuration. Existing Alacritty files and standalone Yazi preferences stay in place.
- [File Picker](picker.md) installs a user D-Bus service and routes only the dwm FileChooser portal. It sets the portal preference for local default Firefox profiles and integrates with managed Qt themes. Log in again after installing and reopen Firefox. Run `zdwm picker restore` for graphical dialogs.
- The directory association and VSCodium external terminal follow the desktop defaults. Existing explicit third-party terminal overrides take precedence.
- The installer replaces the recognized Zanaty Fastfetch block in `~/.bashrc` or adds a conditional hook. The two-line Zanaty Starship preset receives a named palette. Other prompt layouts and unrelated VSCodium settings stay untouched.
- The Qt option connects the user qt5ct and qt6ct appearance sections. Known Emerald KDE color overrides are migrated while unrelated KDE preferences remain in place. GTK uses XSettings. The session publishes the matching light/dark preference through GSettings where writable and restores the previous preference on normal exit.

## Start a session

The installer links `~/.local/bin/zdwm` and user desktop files. Add `~/.local/bin` to PATH in any external shell that cannot find it. The session prepares its own PATH. Repeated installation checks existing links and refuses conflicting files. Resolve reported conflicts manually after saving a copy.

For a display manager that only reads system sessions, accept the install prompt or rerun with `--session-entry`. It writes `/usr/share/xsessions/zanaty-dwm.desktop` with the display name **zdwm** and the installing account’s absolute launcher path. Existing session selections keep the historical ID. Use per-user startx configuration for separate installations on shared systems. Keep a known working login option until you have tried the new one. The greeter and display manager stay unchanged.

For startx, back up your existing `~/.xinitrc` and use the following as its final session command. Keep your existing initialization commands.

```sh
exec "$HOME/.local/bin/zdwm" session
```

Choose zdwm when you are ready to start a fresh X session. Check the terminal, launcher, lock and unlock before relying on lid or sleep behavior. Automatic idle locking defaults to zero minutes (disabled). Configure it in Power.

## Migration from zanaty-dwm

Keep a backup of the entire v1 checkout including its compiled binary, local edits, symlinks and settings. Keep the old checkout in place while the old login entry references it. Install from the updated source. On first install, a matching saved wallpaper is copied from the source into private configuration. Saved player and AC policy selections are copied where available. Existing zdwm TOML settings take precedence. Hand-edited C rules, external dotfiles and custom shell scripts need individual review.

If the existing login entry calls this checkout's `scripts/start-dwm.sh`, run `zdwm login zdwm` to opt in for its next launch. Switch back with `zdwm login legacy` from a terminal or TTY before your next login. The legacy option requires the original compiled dwm and its supporting files. A new clone should use the normal zdwm entry.

## Updates and rollback

1. Run `zdwm backup` and keep your source edits safe.
2. Use `zdwm update` from a clean Git installation. This accepts a fast-forward only. If you moved the checkout, run `./install.sh --upgrade` there to register its location.
3. Existing applications keep running. New C code or session startup choices load on the next login. There is no in-place restart command. During an upgrade from 2.0.0, use `~/.local/bin/zdwm settings` directly until the next normal login. That release pinned shortcuts and the GTK environment to the old session. Leave Fastfetch off until the new supervisor is running.
4. For a bad desktop preference use `zdwm restore` or pass a snapshot filename from `~/.local/state/zdwm/history`. For a bad binary, run `./install.sh --rollback` in the checkout. The two operations are independent.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| No session in the greeter | Check the shared entry and that the user CLI is executable. Try startx from a spare TTY with a working X setup. |
| Login returns immediately | Read `~/.local/state/zdwm/session.log` locally. Run `zdwm doctor` from another session. Check D-Bus and the X server. |
| Invalid configuration | Restore a known-good snapshot. For valid TOML with stale generated files, review `zdwm doctor --fix`. |
| Wrong color or font | Run `zdwm doctor --theme`. Review any application overrides or missing toolkit plugins in the report. |
| Key does nothing | Check the command is installed and compare `zdwm shortcuts --list` with your XKB options and other global shortcuts. |
| Missing audio, network or brightness | Check `wpctl status`, `nmcli device` and backlight access. Review service status and permissions before changing anything. |

## Uninstall

From a different session run `./uninstall.sh --dry-run`. Review the paths, then run `./uninstall.sh`. Add `--session-entry` only to remove the matching shared entry created by this account if no other account uses it. A modified installation is retained for inspection. Preferences, snapshots, user-created launchers, unrelated dotfiles and packages stay in place. Restore your previous startx command if you changed it.
