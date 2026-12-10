#!/bin/sh
# Run the settings app's Qt Quick tests offscreen, without a desktop bus, backend or device access.
#
#   scripts/test-ui.sh [RESULTS_DIR]
#
# tests/qml needs KDE Bigscreen UI (org.kde.bigscreen.ui): installed with Qt, or on
# QML_IMPORT_PATH, which is passed through. tests/qml-missing runs with that module hidden by
# tests/fixtures/qml-shadow. With RESULTS_DIR, each run writes JUnit XML there.
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
results=${1:-}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
export HOME="$work/home" XDG_CONFIG_HOME="$work/config" XDG_DATA_HOME="$work/data"
export XDG_CACHE_HOME="$work/cache" XDG_STATE_HOME="$work/state" XDG_RUNTIME_DIR="$work/runtime"
mkdir -p "$HOME" "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent/remote-ui-system-bus
# Main.qml asks GitHub for the newest release: send it nowhere.
export http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 no_proxy=
runner=
for candidate in qmltestrunner6 qmltestrunner-qt6 /usr/lib/qt6/bin/qmltestrunner /usr/lib64/qt6/bin/qmltestrunner qmltestrunner; do
    if command -v "$candidate" >/dev/null 2>&1; then runner=$(command -v "$candidate"); break; fi
done
[ -n "$runner" ] || { echo "qmltestrunner not found" >&2; exit 1; }
qml=
for candidate in qml6 qml-qt6 /usr/lib/qt6/bin/qml /usr/lib64/qt6/bin/qml; do
    if command -v "$candidate" >/dev/null 2>&1; then qml=$(command -v "$candidate"); break; fi
done
shadow="$here/tests/fixtures/qml-shadow${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}"
status=0

# with IMPORT_PATH COMMAND...: runs COMMAND with that QML_IMPORT_PATH ("" leaves it as it is).
with() {
    if [ -n "$1" ]; then imports=$1; shift; env QML_IMPORT_PATH="$imports" "$@"; else shift; "$@"; fi
}

run() {
    name=$1 imports=$2 input=$3
    if [ -n "$results" ]; then
        with "$imports" dbus-run-session -- "$runner" -input "$input" -o "$results/ui-$name.xml,junitxml" -o -,txt || status=1
    else
        with "$imports" dbus-run-session -- "$runner" -input "$input" || status=1
    fi
}

run components "" "$here/tests/qml"
run missing-module "$shadow" "$here/tests/qml-missing"

# The self-test: 0 when the pages load, 1 when they do not.
if [ -n "$qml" ]; then
    selftest() {
        set +e
        with "$3" timeout 60 dbus-run-session -- "$qml" "$here/ui/Main.qml" -- --self-test > "$work/selftest.log" 2>&1
        code=$?
        set -e
        if [ "$code" -eq "$1" ]; then echo "PASS   : self-test $2 exits $1"; else
            echo "FAIL!  : self-test $2 exits $code, expected $1"; cat "$work/selftest.log"; status=1; fi
    }
    selftest 0 "with the module" ""
    selftest 1 "without the module" "$shadow"
else
    echo "FAIL!  : self-test: no qml runtime found"; status=1
fi
exit "$status"
