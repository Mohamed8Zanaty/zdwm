# Desktop audit and verification

[Home](../README.md) · [Architecture](architecture.md) · [Test instructions](../CONTRIBUTING.md)

## Findings

| Area | Finding | Change |
| --- | --- | --- |
| Startup | The display manager used a checkout script. Several commands assumed a particular home directory or capitalization. | Installed releases resolve their own paths. A separate compatibility entry preserves the old startup route. |
| Window manager | Competing configuration headers, embedded commands and separate key help could drift. | One C configuration includes a generated action table. Runtime data covers layout, appearance, keys and rules. |
| X11 input | Layout toggles, Wi-Fi, notification history, floating layout and optional Satr bindings need distinct combinations. | A common validator checks conflicts. US stays first for X keysyms. Super+C opens the editor. |
| Rendering | A single-script text path was insufficient for Arabic and mixed-direction titles. | Pango shapes text. The bar supports rounded numbered workspaces, configurable modules and text fallbacks. |
| Effects | Older compositor options and separate hardcoded palettes made switching inconsistent. | Generate Picom rules, Dunst urgency sections, launcher, terminal and toolkit colors together. Reload affected session components. |
| Hardware | Fixed device names, implicit privileges and unguarded output changes could break other setups. | Probe native services, hand credential prompts to nmcli and guard XRandR changes with a timeout. |
| Updates | Building in the active checkout could replace a working binary. A Python helper initially wrote caches into a verified release. | Build privately, verify manifests and switch links. Disable installed helper bytecode writes. Refuse to remove modified builds. |
| User data | A desktop can contain unrelated XDG overrides, custom commands and private wallpapers. | Preserve external files. Separate local commands from portable profiles. Keep history private. |

The previous artwork and a copied system Dolphin desktop entry lacked independent redistribution information. They are excluded from the new source tree and install payload. Keep private copies before migrating from v1. The new logo, banner, hand-authored SVG interface symbols and four vector landscapes are original project assets. dwm retains its own license. Applications, libraries, fonts and icon sets are obtained separately from the system.

## Local verification

- Built the C manager in temporary directories and ran Python unit tests, Ruff, ShellCheck, shell syntax checks and desktop-file validation. Checked malformed input, conflicting edits, profile restrictions, simulated live reload failure and history restoration.
- Exercised minimal, standard upgrade and full installation paths on Void with a disposable home. Tested another checkout location, paths containing spaces, custom XDG roots, repeated installation, foreign links, modified files, rollback and removal.
- Used an authenticated Xvfb server and a separate session bus at 1366×768 and 1920×1080. Started the installed manager, triggered the real editor shortcut, visited 15 pages, tested Apply and Cancel, checked XKB groups, workspace selection, clickable indicators, custom commands, palette changes and revision acknowledgements. Reviewed clean screenshots. Ran the editor offscreen as a second check.
- Tested Picom, Dunst including reload and pause, xsettingsd, Rofi theme parsing and an Alacritty launch. Also ran the nested manager under Clang AddressSanitizer and UndefinedBehaviorSanitizer with leak detection disabled.
- In one 1366×768 Xvfb comparison with no client windows, the original and new dwm processes used 9,484 and 11,128 KiB RSS respectively after 650 ms. Neither accumulated a measurable CPU tick over the next five seconds. This is a single idle window-manager sample. It excludes the supervisor, bar, compositor, editor and other applications. The extra memory includes text shaping libraries. No general performance gain is claimed.

## Verification boundaries

Xvfb preview skips hardware startup. It cannot establish real display-manager behavior, GPU-specific blur, suspend, lid events, lock and unlock, physical monitor recovery, input hardware, live device switching, pairing or package changes. No disruptive power actions were exercised. The bar has no embedded system tray. Toolkit theming is best effort. Existing personal overrides remain in force. Optional programs and hardware features vary by machine.
