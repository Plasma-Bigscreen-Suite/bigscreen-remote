#!/bin/sh
# Run the real settings controls offscreen, without a desktop bus, backend or device access.
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
export HOME="$work/home" XDG_CONFIG_HOME="$work/config" XDG_DATA_HOME="$work/data"
export XDG_CACHE_HOME="$work/cache" XDG_STATE_HOME="$work/state" XDG_RUNTIME_DIR="$work/runtime"
mkdir -p "$HOME" "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent/remote-ui-system-bus
if command -v qmltestrunner6 >/dev/null 2>&1; then
    runner=$(command -v qmltestrunner6)
else
    runner=/usr/lib/qt6/bin/qmltestrunner
fi
dbus-run-session -- "$runner" -input "$here/tests/qml" "$@"
