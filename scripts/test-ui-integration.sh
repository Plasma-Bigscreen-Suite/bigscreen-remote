#!/bin/sh
# Drive the settings app with keys through the real Backend.qml, over a private session bus, to
# the real settings service (tests/fixtures/settings_service.py) on a copy of the example config,
# then check the file: the changes made are in it, and everything else it had is kept.
#
#   scripts/test-ui-integration.sh [RESULTS_DIR]
#
# Needs KDE Bigscreen UI and org.kde.plasma.workspace.dbus (QML_IMPORT_PATH is passed through),
# and PYTHON (default python3) with dbus-next and this package installed.
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
results=${1:-}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
export HOME="$work/home" XDG_CONFIG_HOME="$work/config" XDG_DATA_HOME="$work/data"
export XDG_CACHE_HOME="$work/cache" XDG_STATE_HOME="$work/state" XDG_RUNTIME_DIR="$work/runtime"
mkdir -p "$HOME" "$XDG_CONFIG_HOME/bigscreen-remote" "$XDG_DATA_HOME/applications" "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent/remote-ui-system-bus
export http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 no_proxy=
runner=
for candidate in qmltestrunner6 qmltestrunner-qt6 /usr/lib/qt6/bin/qmltestrunner /usr/lib64/qt6/bin/qmltestrunner qmltestrunner; do
    if command -v "$candidate" >/dev/null 2>&1; then runner=$(command -v "$candidate"); break; fi
done
[ -n "$runner" ] || { echo "qmltestrunner not found" >&2; exit 1; }
config=$XDG_CONFIG_HOME/bigscreen-remote
cp "$here/config/config.example.toml" "$config/config.toml"
cp "$config/config.toml" "$work/original.toml"
printf '[Desktop Entry]\nType=Application\nName=Kodi\n' > "$XDG_DATA_HOME/applications/kodi.desktop"

cat > "$work/run.sh" <<'INNER'
set -eu
"${PYTHON:-python3}" "$HERE/tests/fixtures/settings_service.py" "$CONFIG" --apps "$XDG_DATA_HOME" > "$WORK/service.log" 2>&1 &
service=$!
for _ in $(seq 50); do grep -q ready "$WORK/service.log" && break; sleep 0.1; done
grep -q ready "$WORK/service.log" || { cat "$WORK/service.log" >&2; exit 1; }
status=0
if [ -n "$RESULTS" ]; then
    "$RUNNER" -input "$HERE/tests/qml-integration" -o "$RESULTS/ui-integration.xml,junitxml" -o -,txt || status=1
else
    "$RUNNER" -input "$HERE/tests/qml-integration" || status=1
fi
kill "$service"
exit "$status"
INNER
status=0
HERE=$here WORK=$work CONFIG=$config RUNNER=$runner RESULTS=$results dbus-run-session -- sh "$work/run.sh" || status=1

# What the app wrote: the three changes, and the rest of the file as it was.
"${PYTHON:-python3}" - "$work/original.toml" "$config" <<'PY' || status=1
import sys, tomllib
from pathlib import Path

original_text = Path(sys.argv[1]).read_text()
folder = Path(sys.argv[2])
expected = tomllib.loads(original_text)
expected["timing"]["hold_ms"] = 1000
expected["buttons"]["sleep"] = expected["buttons"].pop("power")
saved = tomllib.loads((folder / "config.toml").read_text())
problems = []
if saved != expected:
    for key in sorted(set(saved) | set(expected)):
        if saved.get(key) != expected.get(key):
            problems.append(f"[{key}] is {saved.get(key)!r}, expected {expected.get(key)!r}")
if (folder / "config.toml.bak").read_text() != original_text:
    problems.append("config.toml.bak is not the file as it was")
lights = tomllib.loads((folder / "lights.toml").read_text())
if lights.get("hyperhdr") != "http://hyperhdr.test:8090/json-rpc":
    problems.append(f"lights.toml has {lights!r}")
for problem in problems:
    print("FAIL!  : saved config:", problem)
if not problems:
    print("PASS   : saved config: the three changes are in it, everything else is kept, the old file is config.toml.bak")
sys.exit(1 if problems else 0)
PY
exit "$status"
