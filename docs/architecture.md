# How zdwm fits together

[Home](../README.md) · [Settings](guide.md) · [Audit](audit.md)

## From editor to X11

1. The CLI and PySide6 editor read the same [schema](../zdwm/model.py). The GUI works on a draft. Slow probes run in Qt workers. Closing the editor leaves no editor service.
2. [The store](../zdwm/store.py) checks types, ranges, key conflicts, paths and the revision observed by the caller. Writers take a per-user flock. Snapshots use private permissions.
3. [The renderer](../zdwm/render.py) combines the model and [palettes](../themes/palettes.toml). It builds a new directory of data files and checks generated formats. A symlink switch publishes the set. The preferences file is replaced separately. An interrupted write can leave a mismatch that Doctor detects.
4. A private Unix socket lets the [session](../zdwm/session.py) apply affected integrations. The X11 root property wakes dwm. [The C reader](../dwm/runtime.h) parses the private settings projection into a temporary structure, updates the display and acknowledges the revision. An ordinary reload failure restores the prior files and requests a compensating reload. External hardware and independent applications have their own state.
5. The bar reads a compact status value on X11. The Python process samples selected modules and checks the generated status settings. The manager handles tag drawing, previews and input.

## Binding and build boundaries

[bindings.py](../zdwm/bindings.py) produces a fixed C action table at compile time. Runtime data supplies keysyms, masks and local command indexes. Executables in local configuration are split into argument vectors. Imported profiles cannot supply executable fields. X11 clients on a shared display remain within the same trust boundary.

The [installer](../zdwm/install.py) builds in a fresh directory, checks the binary and imports, and records a manifest of regular files. A content-derived release name and current/previous links allow switching builds without touching the checkout binary. The installer refuses to overwrite unrelated links or remove altered releases. This manifest detects changes and does not authenticate the source. Use a trusted checkout.

## Session lifetime

The desktop starts under a session bus. A small supervisor tracks its own children, handles delayed startup and serves reload requests. It checks for an existing window manager and avoids starting duplicate shared components where detected. The status helper and menus retain their legacy filenames to support existing launchers. Normal installations do not need the source tree to start. Updates use the last recorded checkout.

X11 screensaver events pass through xss-lock. The default lock-only lid policy requests an elogind inhibitor when an ACPI lid path exists. System policy leaves lid actions to the host. Check support on the target laptop. No systemd units, global environment changes or replacement login shells are required.
