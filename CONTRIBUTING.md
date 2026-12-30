# Contributing

Use a branch from main. Keep desktop preferences in the schema and add tests for new ranges, defaults, migrations and failure cases. Preserve upstream license notices. Avoid hardcoded home directories and global configuration edits.

## Local checks

On Void, install the [build dependencies](docs/install.md#dependencies), Ruff, ShellCheck and desktop-file-utils. Run as a regular user.

```sh
make check
make build
make test
make x11
```

The build uses staging. The lifecycle test requires Void and the editor dependencies. The X11 suite additionally uses Xvfb, xauth, xdotool, libXtst, Rofi, feh, Picom, Dunst, xsettingsd, Kitty, Yazi and their [file tools](docs/files.md) and a working software GL stack. It creates a temporary home, a new X display and a private session bus. Do not invoke its Python driver against a real desktop. For a sanitizer run with Clang runtime libraries available, use `CC=clang SANITIZE=1 ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 make x11`.

Include test results and limitations in your pull request. Use isolated screenshots for visual changes. Exclude local logs, device identifiers, real network names, startup commands, credentials and private paths.
