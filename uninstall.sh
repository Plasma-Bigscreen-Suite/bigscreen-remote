#!/bin/sh
# Remove Bigscreen Remote for the current user. The config is kept.
set -eu

data=${XDG_DATA_HOME:-$HOME/.local/share}/bigscreen-remote
config_dir=${XDG_CONFIG_HOME:-$HOME/.config}/bigscreen-remote
units=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
handler_dropin=app-org.kde.plasma.bigscreen.inputhandler@.service.d

for unit in bigscreen-remote-update.timer bigscreen-remote.service; do
    if [ -f "$units/$unit" ] && ! systemctl --user disable --now "$unit"; then
        echo "Could not stop $unit; installed files were kept. Fix the user service error and retry uninstall.sh." >&2
        exit 1
    fi
done
[ -x "$data/venv/bin/bigscreen-remote" ] && "$data/venv/bin/bigscreen-remote" settings --close 2>/dev/null || true
rm -f "$units/bigscreen-remote.service" "$HOME/.local/bin/lights"
rm -f "$units/bigscreen-remote-update.service" "$units/bigscreen-remote-update.timer"
rm -rf "$units/$handler_dropin"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/bigscreen-remote-settings.desktop"
systemctl --user daemon-reload
rm -rf "$data"

echo "Removed. Bigscreen's input handler comes back at the next login."
echo "Your config is still in $config_dir"
