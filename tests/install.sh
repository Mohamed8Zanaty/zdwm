#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")/.."
umask 077
export CARGO_HOME="${CARGO_HOME:-$HOME/.cargo}" RUSTUP_HOME="${RUSTUP_HOME:-$HOME/.rustup}"
user_opt="$HOME/.local/opt/xournalpp-solid"
archive="${XDG_CACHE_HOME:-$HOME/.cache}/zdwm/zathura-2026.12.22.tar.xz"
if [ -f "$archive" ]; then export ZDWM_ZATHURA_SOURCE="${ZDWM_ZATHURA_SOURCE:-$archive}"; fi
user_tools="${XDG_DATA_HOME:-$HOME/.local/share}/zdwm"
work=$(mktemp -d)
trap 'python3 -c "import shutil,sys;shutil.rmtree(sys.argv[1])" "$work"' EXIT
export HOME="$work/another user" XDG_CONFIG_HOME="$work/cfg dir" XDG_DATA_HOME="$work/data" XDG_STATE_HOME="$work/state"
unset ZDWM_SOCKET ZDWM_GEN DISPLAY DBUS_SESSION_BUS_ADDRESS
export PATH="$HOME/.local/bin:$PATH"
if [ -x "$user_opt/bin/xournalpp" ]; then
    mkdir -p "$HOME/.local/opt"
    ln -s "$user_opt" "$HOME/.local/opt/xournalpp-solid"
fi
if [ -f "$user_tools/mpv/thumbfast.lua" ]; then
    mkdir -p "$XDG_DATA_HOME/zdwm/mpv"
    cp "$user_tools/mpv/thumbfast.lua" "$XDG_DATA_HOME/zdwm/mpv/"
fi
if [ -d "$user_tools/tools/pdf-20261223" ]; then
    mkdir -p "$XDG_DATA_HOME/zdwm/tools"
    ln -s "$user_tools/tools/pdf-20261223" "$XDG_DATA_HOME/zdwm/tools/"
    ln -s "$user_tools/python" "$XDG_DATA_HOME/zdwm/python"
fi
mkdir -p "$HOME/.local/bin" "$work/a checkout"
cp -R patches assets bin config dwm scripts themes zdwm wallpapers install.sh uninstall.sh "$work/a checkout/"
mkdir -p "$work/a checkout/zdown"
cp -R zdown/Cargo.toml zdown/Cargo.lock zdown/src "$work/a checkout/zdown/"
mkdir -p "$work/a checkout/zdwmd"
cp -R zdwmd/Cargo.toml zdwmd/Cargo.lock zdwmd/build.rs zdwmd/src "$work/a checkout/zdwmd/"
cd "$work/a checkout"
mkdir -p "$XDG_CONFIG_HOME/zathura"
printf '[Default Applications]\napplication/pdf=existing.desktop;\n' > "$XDG_CONFIG_HOME/mimeapps.list"
printf 'set zoom-step 12\n' > "$XDG_CONFIG_HOME/zathura/zathurarc"
./install.sh --dry-run
test ! -e "$XDG_DATA_HOME/zdwm/current"
test ! -e "$XDG_DATA_HOME/zdwm/releases"
ln -s "$work/foreign" "$HOME/.local/bin/zdwm"
if ./install.sh --minimal; then exit 1; fi
test -L "$HOME/.local/bin/zdwm"
unlink "$HOME/.local/bin/zdwm"
./install.sh --minimal
test -x "$HOME/.local/bin/zdown"
test -x "$XDG_DATA_HOME/zdwm/current/bin/zdwmd"
test -x "$HOME/.local/bin/zdwm-xournal"
test -f "$XDG_DATA_HOME/applications/com.github.xournalpp.xournalpp.desktop"
test -f "$XDG_CONFIG_HOME/mpv/mpv.conf"
zdwm shortcuts --list | grep -i 'Super+Shift+d .*zdown'
test -f "$XDG_DATA_HOME/applications/zdown.desktop"
test -f "$XDG_DATA_HOME/icons/hicolor/scalable/apps/zdown.svg"
test ! -e "$XDG_DATA_HOME/applications/zdwm-control-center.desktop"
printf '[Ink]\npins = ["#4179ab"]\n' > "$XDG_CONFIG_HOME/zdwm/pdf-tools.toml"
cp "$XDG_CONFIG_HOME/zdwm/pdf-tools.toml" "$work/pins.toml"
zdwm login zdwm
test "$(cat "$XDG_STATE_HOME/zdwm/login")" = zdwm
zdwm login legacy
test "$(cat "$XDG_STATE_HOME/zdwm/login")" = legacy
test "$(cat "$XDG_STATE_HOME/zdwm/login.previous")" = zdwm
zdwm theme apply desert-bloom
zdwm profile save Study
zdwm profile export "$work/backup.toml"
zdwm backup
zdwm theme apply arctic-frost
zdwm restore
test "$(zdwm theme current)" = desert-bloom
zdwm theme apply amethyst-dream
zdwm profile apply Study
zdwm theme apply emerald-midnight
zdwm theme previous
test "$(zdwm theme current)" = desert-bloom
./install.sh --full
test -e "$XDG_DATA_HOME/applications/zdwm-control-center.desktop"
target=$(readlink "$XDG_DATA_HOME/zdwm/current")
./install.sh --full
test "$(readlink "$XDG_DATA_HOME/zdwm/current")" = "$target"
./install.sh --upgrade
test -x "$HOME/.local/bin/zdwm-zathura"
for module in pdf_preferences pdf_toolbar pdf_eraser; do
    test -f "$XDG_DATA_HOME/zdwm/current/zdwm/$module.py"
done
cmp "$work/pins.toml" "$XDG_CONFIG_HOME/zdwm/pdf-tools.toml"
test "$(grep -c '^include ' "$XDG_CONFIG_HOME/zathura/zathurarc")" = 1
grep -q '^set zoom-step 12$' "$XDG_CONFIG_HOME/zathura/zathurarc"
grep -q '^application/pdf=zdwm-zathura.desktop;' "$XDG_CONFIG_HOME/mimeapps.list"
./install.sh --rollback
test ! -e "$XDG_DATA_HOME/applications/zdwm-control-center.desktop"
./install.sh --rollback
test "$(zdwm theme current)" = desert-bloom
mv "$work/a checkout" "$work/moved"
zdwm doctor > "$work/diagnostics"
zdwm shortcuts --list | grep 'Super+Ctrl+n'
if flock -s "$XDG_STATE_HOME/zdwm/active.lock" ./uninstall.sh; then exit 1; fi
test -x "$HOME/.local/bin/zdwm"
echo 'test' > "$XDG_DATA_HOME/zdwm/current/foreign"
if ./uninstall.sh; then exit 1; fi
test -f "$XDG_DATA_HOME/zdwm/current/foreign"
unlink "$XDG_DATA_HOME/zdwm/current/foreign"
./uninstall.sh
test ! -e "$XDG_DATA_HOME/applications/com.github.xournalpp.xournalpp.desktop"
test ! -e "$XDG_CONFIG_HOME/mpv/mpv.conf"
test ! -L "$HOME/.local/bin/zdown"
test ! -L "$HOME/.local/bin/zdwm-zathura"
test ! -L "$XDG_DATA_HOME/applications/zdwm-zathura.desktop"
grep -q '^application/pdf=existing.desktop;' "$XDG_CONFIG_HOME/mimeapps.list"
test "$(cat "$XDG_CONFIG_HOME/zathura/zathurarc")" = "set zoom-step 12"
test ! -L "$HOME/.local/bin/zdwm"
test -f "$XDG_CONFIG_HOME/zdwm/config.toml"
test -f "$XDG_CONFIG_HOME/zdwm/profiles/Study.toml"
python3 -B scripts/migration.py capture "$work/rollback"
./install.sh --minimal
python3 -B scripts/migration.py seal "$work/rollback"
python3 -B scripts/migration.py check "$work/rollback"
python3 -B scripts/migration.py restore "$work/rollback"
test ! -L "$HOME/.local/bin/zdwm-files"
test ! -L "$HOME/.local/bin/zdwm"
echo "Installation lifecycle passed"
