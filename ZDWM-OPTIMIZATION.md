# zdwm optimization handoff

Void Linux x86_64, runit, X11, custom dwm, i7-9750H, 16 GB RAM.
Phase 1 is complete in the working tree. Start Phase 2 next. No Rust code yet.

## Original live baseline

30 seconds via /proc. Memory in MiB. CPU is percent of one logical CPU, excluding children.

| Process | PSS | RSS | CPU | Cadence |
|---|---:|---:|---:|---|
| zdwm picker serve | 21.34 | 37.17 | 0.00% | D-Bus activated, resident |
| emerald-bar.py --status | 19.76 | 34.18 | 0.30% | 3 s plus audio events |
| zdwm session | 13.88 | 24.80 | 0.00% | 1 s wakeup |
| dwm | 2.93 | 12.19 | 0.17% | X11 events |
| lid-lock.sh | 0.71 | 3.37 | 0.07% | 1 s |
| yazi.sh | 0.15 | 1.67 | 0.00% | Per open window |

- Six owned processes used 58.76 MiB PSS, including 55.83 MiB Python/Shell.
- Five direct helpers added 3.12 MiB for 61.88 MiB total PSS. Do not sum RSS.
- Including reaped children, CPU was 0.90% overall, 0.60% for the bar and 0.13% for lid handling.
- Observed minimum launches in 30 s were 29 sleep, 5 playerctl, 5 xsetroot, 3 nmcli and 1 wpctl.
- Empty invocation medians were 15.80 ms Python, 2.59 ms Bash and 0.62 ms sh.

## Phase 1 changes and verification

- `zdwm/portal.py`, `zdwm/store.py` — defer picker and rendering dependencies. Release the bus name
  after 60 s idle only with no pending requests and confirmed D-Bus activation. Otherwise stay resident.
- `scripts/lid-lock.sh` — listen through acpid when available, otherwise use Bash timed reads.
  Keep elogind inhibition, xss-lock and existing lock policy. This laptop needs the 1 s fallback.
- `zdwm/session.py` — SIGCHLD wakeup pipe, control socket and deadlines replace 1 s supervisor polling.
- `zdwm/cli.py`, `zdwm/audio.py` — fast dispatch for common invocations and deferred imports.
- `scripts/emerald-bar.py`, `scripts/emerald-battery.py` — reuse the detailed label and battery readings.
- `tests/test_runtime.py` — regression coverage for child exits, portal safeguards and battery caching.

16 focused tests passed. Private Xvfb/D-Bus tests covered single, multiple, folder, save and cancel.
A Yazi request survived 62 s. Two idle exits followed by public portal reactivation succeeded.
48 launch comparisons matched. Nine-run median editor dispatch to /usr/bin/true fell from 117.12 to 44.38 ms.
One isolated 30 s preview ended at 19.53 MiB picker PSS after use, 14.52 supervisor and 1.29 lid.
Supervisor CPU ticks and sleep launches were both zero. Lock helpers were simulated.
Physical lid, docking and suspend remain untested. No comparable new live total or proven RAM saving.

## Deployment and integration

Source only. The live desktop and installed files are unchanged. Preserve unrelated working-tree edits,
including existing bar and installer changes. No commit, release or deployment was made.
`install.sh` and `zdwm/install.py` build hash-verified trees under `~/.local/share/zdwm/releases`.
Use a future authorized managed install and fresh login. Never patch the immutable release in place.
The supervisor stays pinned to its launch tree while stable launch paths use the `current` symlink.

## Phase 2 — implement zdwmd

1. Follow `assets/zdwm.desktop` → `bin/zdwm session` → `zdwm/session.py` → `Session.startup()`.
   Replace `self.start("bar", "emerald-bar.py", "--status")` with one supervised zdwmd process.
   Preserve preview exclusion, shutdown on session loss and cleanup. Check legacy `scripts/status.sh`.
2. Port `scripts/emerald-bar.py` functions `status()` and `publish()`. Preserve the X11 root window
   name protocol consumed by `dwm/emeraldbar.h`. Publish only changed text using the existing
   `ZB1|` prefix, pipe-separated fields, color digits, icons, font fallbacks and positional IDs.
   Field order is cpu, ram, temp, wifi, bt, volume, light, battery, keys, music, bell, clock, power.
3. Keep `~/.config/zdwm/config.toml` → `zdwm/render.py` → `$ZDWM_GEN/status.json` and `wm`.
   Preserve live reload through the generated symlink, `$ZDWM_WM_CONFIG`, `_ZDWM_RELOAD` and
   `_ZDWM_REVISION`. Reuse `themes/palettes.toml`, `palette()` and `zdwm/typography.py`.
4. Honor configured intervals. At 3 s per tick, music/bell refresh every 6 s, Wi-Fi/BT every 9 s
   and battery alerts every 12 s. Preserve `zdwm/audio.py` Monitor events, fallback and hotplug.
5. Port `scripts/emerald-battery.py` Monitor and AutoPower together. Keep independent 1 s AC checks,
   debounce, retries, profile verification, alerts and `ac-switch.disabled`. Avoid duplicate monitors.
6. Integrate the binary into `zdwm/install.py` build and manifest. Keep Python click actions until Phase 3.

## Phases 3 and 4

- Phase 3 — route `dwm/emeraldbar.h` → `emerald-bar.py action(key, n)` and media bindings in
  `zdwm/bindings.py` through zdwmd. Preserve `scripts/media.sh`, `scripts/media-before-osd.sh`,
  `zdwm/audio.py` and `scripts/emerald-osd.py` behavior, including burst handling and reduced motion.
- Phase 4 — repeat the 30 s live sample after confirming new processes are running. Compare PSS,
  CPU including children, process counts, launches and latency. Reassess native work from evidence.
