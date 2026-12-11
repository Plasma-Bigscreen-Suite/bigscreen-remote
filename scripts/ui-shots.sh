#!/bin/sh
# Pictures of every settings page that --page reaches, offscreen, against the real settings
# service (tests/fixtures/settings_service.py) on a private session bus, with the example config
# in a private home. Nothing outside a temporary folder is read or written but OUT.
#
#   scripts/ui-shots.sh OUT [WIDTHxHEIGHT] [UI_DIR]
#
# WIDTHxHEIGHT is the window size (default 1920x1080); UI_DIR is the app to draw (default ui/ of
# this checkout), so the same pages can be drawn from another checkout and compared. PYTHON is a
# Python with dbus-next and this package installed (default python3).
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
[ $# -ge 1 ] || { sed -n '2,10p' "$0" >&2; exit 2; }
out=$1
size=${2:-1920x1080}
ui=${3:-$here/ui}
mkdir -p "$out"
out=$(CDPATH='' cd -- "$out" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
export HOME="$work/home" XDG_CONFIG_HOME="$work/config" XDG_DATA_HOME="$work/data"
export XDG_CACHE_HOME="$work/cache" XDG_STATE_HOME="$work/state" XDG_RUNTIME_DIR="$work/runtime"
mkdir -p "$HOME" "$XDG_CONFIG_HOME/bigscreen-remote" "$XDG_DATA_HOME/applications" "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent/remote-ui-system-bus
# The About page asks GitHub for the newest release: send it nowhere, so every picture agrees.
export http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 no_proxy=

cp -R "$ui" "$work/ui"
sed -i "s/^    width: 1920$/    width: ${size%x*}/; s/^    height: 1080$/    height: ${size#*x}/" "$work/ui/Main.qml"
cp "$here/config/config.example.toml" "$XDG_CONFIG_HOME/bigscreen-remote/config.toml"
printf '[Desktop Entry]\nType=Application\nName=Kodi\n' > "$XDG_DATA_HOME/applications/kodi.desktop"
printf '[Desktop Entry]\nType=Application\nName=YouTube\n' > "$XDG_DATA_HOME/applications/org.you.tube.desktop"

cat > "$work/run.sh" <<'EOF'
set -eu
"${PYTHON:-python3}" "$HERE/tests/fixtures/settings_service.py" "$XDG_CONFIG_HOME/bigscreen-remote" \
    --apps "$XDG_DATA_HOME" --active-app kodi > "$WORK/service.log" 2>&1 &
service=$!
for _ in $(seq 50); do grep -q ready "$WORK/service.log" && break; sleep 0.1; done
grep -q ready "$WORK/service.log" || { cat "$WORK/service.log" >&2; exit 1; }
shoot() {
    name=$1; shift
    timeout 60 qml6 "$WORK/ui/Main.qml" -- "$@" --shot "$OUT/$name.png" > "$WORK/$name.log" 2>&1 || true
    [ -s "$OUT/$name.png" ] || { echo "no picture: $name" >&2; cat "$WORK/$name.log" >&2; }
}
shoot buttons
for page in lights timing about add button:lights button:power "button:power:9" "button:Volume up" \
            action:lights:tap action:power:hold overlay:lights:tap overlay:power:double; do
    shoot "$(echo "$page" | tr ': ' '__')" --page "$page"
done
kill "$service"
EOF
HERE=$here WORK=$work OUT=$out dbus-run-session -- sh "$work/run.sh"
ls "$out"
