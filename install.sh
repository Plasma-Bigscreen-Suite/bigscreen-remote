#!/bin/sh
# Install or upgrade Bigscreen Remote for the current user, from a checkout or an unpacked release:
#
#   ./install.sh              install, enable and (re)start the service
#   ./install.sh --no-start   install only
#   ./install.sh --source DIR install the package from DIR instead of this script's folder
#   ./install.sh --package FILE  install the package from this wheel (get.sh passes a release's)
#   ./install.sh --no-auto-update  do not look for a newer release once a day
#
# Nothing here runs sudo. Re-running upgrades in place and never overwrites the config.
set -eu

source_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
start=1
package=
auto_update=1
while [ $# -gt 0 ]; do
    case "$1" in
        --source) [ $# -ge 2 ] || { echo "--source needs a folder" >&2; exit 2; }; source_dir=$2; shift ;;
        --no-start) start=0 ;;
        --package) [ $# -ge 2 ] || { echo "--package needs a file" >&2; exit 2; }; package=$2; shift ;;
        --no-auto-update) auto_update=0 ;;
        -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
    shift
done

# Overridable for tests.
root=${BIGSCREEN_REMOTE_ROOT:-}
uinput=${BIGSCREEN_REMOTE_UINPUT:-/dev/uinput}
groups=${BIGSCREEN_REMOTE_GROUPS:-$(id -nG)}

data=${XDG_DATA_HOME:-$HOME/.local/share}/bigscreen-remote
config_dir=${XDG_CONFIG_HOME:-$HOME/.config}/bigscreen-remote
units=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
bin=$HOME/.local/bin
applications=${XDG_DATA_HOME:-$HOME/.local/share}/applications
handler_dropin=app-org.kde.plasma.bigscreen.inputhandler@.service.d
handler_units='app-org.kde.plasma.bigscreen.inputhandler@*.service'

for tool in python3 systemctl; do
    command -v "$tool" >/dev/null 2>&1 || { echo "install.sh needs $tool" >&2; exit 1; }
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || {
    echo "Bigscreen Remote needs Python 3.12 or newer" >&2; exit 1; }

# Permissions the daemon needs at runtime. It never runs as root.
problems=0
case " $groups " in
    *" input "*) ;;
    *)  echo "You are not in the 'input' group, so the remote cannot be read. Fix with:" >&2
        echo "    sudo usermod -aG input $(id -un)    (then log out and in again)" >&2
        problems=1 ;;
esac
if [ ! -w "$uinput" ]; then
    echo "$uinput is not writable, so keys cannot be passed on. Fix with:" >&2
    echo "    sudo cp $source_dir/udev/70-bigscreen-remote.rules /etc/udev/rules.d/" >&2
    echo "    sudo udevadm control --reload && sudo udevadm trigger $uinput" >&2
    problems=1
fi
[ "$problems" -eq 0 ] || exit 1
command -v cec-client >/dev/null 2>&1 ||
    echo "Warning: cec-client is not installed; volume and TV wake will not work (package: cec-utils)." >&2

echo "Installing into $data"
mkdir -p "$data" "$config_dir" "$units" "$bin"
[ -x "$data/venv/bin/pip" ] || python3 -m venv "$data/venv"
"$data/venv/bin/pip" install --quiet --upgrade "${package:-$source_dir}"

if [ ! -e "$config_dir/config.toml" ]; then
    cp "$source_dir/config/config.example.toml" "$config_dir/config.toml"
    echo "Wrote the default config: $config_dir/config.toml"
fi
"$data/venv/bin/bigscreen-remote" check-config "$config_dir/config.toml" || {
    echo "Fix the config, then run install.sh again. Nothing was started." >&2; exit 1; }

cp "$source_dir/contrib/lights/lights.py" "$bin/lights"
chmod 755 "$bin/lights"
cp "$source_dir/systemd/bigscreen-remote.service" "$units/bigscreen-remote.service"
# The nightly update: a timer runs "bigscreen-remote update", which runs this copy of get.sh.
cp "$source_dir/systemd/bigscreen-remote-update.service" "$source_dir/systemd/bigscreen-remote-update.timer" "$units/"
# The update runs while the old get.sh is still being read by its shell, which goes on reading
# the file after this install returns: write the new one beside it and move it into place, so
# that shell reads the rest of the old file and not part of the new one.
cp "$source_dir/get.sh" "$data/get.sh.new"
mv -f "$data/get.sh.new" "$data/get.sh"
# The uninstaller, where it stays after the release folder it came in is gone.
cp "$source_dir/uninstall.sh" "$data/uninstall.sh.new"
mv -f "$data/uninstall.sh.new" "$data/uninstall.sh"

# The settings app: QML run by qml6, shown as a tile on the Bigscreen home screen. The tile runs
# "bigscreen-remote settings", which brings back the copy that is open instead of starting another.
# A copy that is open now still has the old pages, so it is closed.
"$data/venv/bin/bigscreen-remote" settings --close || true
rm -rf "$data/ui"
cp -R "$source_dir/ui" "$data/ui"
mkdir -p "$applications"
cat > "$applications/bigscreen-remote-settings.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Remote Settings
Comment=Change what the remote's buttons do
Exec="$data/venv/bin/bigscreen-remote" settings
Icon=$data/ui/icon.svg
Terminal=false
Categories=Settings;
X-KDE-FormFactors=mediacenter
EOF
command -v qml6 >/dev/null 2>&1 ||
    echo "Warning: qml6 is not installed, so the Remote Settings app will not open." >&2
# The app's pages need KDE Bigscreen UI (org.kde.bigscreen.ui). Look where Qt and the app's tile
# look: Qt's own QML folder, QML_IMPORT_PATH, and the suite's private build.
bigscreen_ui=
qt_qml=$(qtpaths6 --query QT_INSTALL_QML 2>/dev/null || true)
old_ifs=$IFS
IFS=:
for folder in $qt_qml ${QML_IMPORT_PATH:-} \
              "${XDG_DATA_HOME:-$HOME/.local/share}"/bigscreen-suite/bigscreen-ui/lib*/*/qml \
              "${XDG_DATA_HOME:-$HOME/.local/share}"/bigscreen-suite/bigscreen-ui/lib*/qml; do
    [ -n "$folder" ] && [ -f "$folder/org/kde/bigscreen/ui/qmldir" ] && bigscreen_ui=$folder
done
IFS=$old_ifs
[ -n "$bigscreen_ui" ] || {
    echo "Warning: KDE Bigscreen UI (org.kde.bigscreen.ui) is not installed, so the Remote Settings" >&2
    echo "app will show only a message. The remote itself keeps working. To see what to install," >&2
    echo "run: bigscreen-suite doctor" >&2; }

# Only one program can hold the CEC adapter, and Bigscreen's input handler opens it whatever its
# settings say. This drop-in makes its unit skip starting for as long as Bigscreen Remote is
# installed. Bigscreen loses its gamepad support; the TV's own remote is handled by the daemon.
mkdir -p "$units/$handler_dropin"
printf '[Unit]\nConditionPathExists=!%s\n' "$data" > "$units/$handler_dropin/bigscreen-remote.conf"
systemctl --user daemon-reload
systemctl --user stop "$handler_units" 2>/dev/null || true
echo "Stopped Bigscreen's input handler and kept it from starting; Bigscreen Remote owns CEC now."

# The scripts this replaces.
if [ -e "$units/remote-lights.service" ]; then
    systemctl --user disable --now remote-lights.service || true
    echo "Stopped remote-lights.service; the lights button is now a binding in the config."
fi
old=
for path in /etc/systemd/system/cec-remote.service /etc/systemd/system/cec.service \
            /usr/local/bin/cec-remote.py /usr/lib/systemd/system-sleep/cec-tv; do
    [ -e "$root$path" ] && old="$old $path"
done
if [ -n "$old" ]; then
    echo
    echo "Older scripts that hold the remote and the CEC adapter are still installed."
    echo "Bigscreen Remote cannot take over until you remove them, as root:"
    echo "    sudo systemctl disable --now cec-remote.service cec.service"
    echo "    sudo rm -f$old /run/cec.fifo"
    echo "    sudo systemctl daemon-reload"
    echo
fi

if [ "$start" -eq 1 ]; then
    if [ "$auto_update" -eq 1 ]; then
        systemctl --user enable --now bigscreen-remote-update.timer
        echo "Bigscreen Remote installs new versions by itself, at night. Turn that off with:"
        echo "    systemctl --user disable --now bigscreen-remote-update.timer"
    else
        systemctl --user disable --now bigscreen-remote-update.timer 2>/dev/null || true
    fi
    systemctl --user enable bigscreen-remote.service
    systemctl --user restart bigscreen-remote.service
    echo "Started. Follow it with: journalctl --user -u bigscreen-remote -f"
else
    echo "Installed. Start it with: systemctl --user enable --now bigscreen-remote"
fi
