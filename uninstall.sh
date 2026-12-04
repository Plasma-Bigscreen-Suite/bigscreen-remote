#!/bin/sh
# Remove Bigscreen Remote for the current user. The config is kept.
set -eu

data=${XDG_DATA_HOME:-$HOME/.local/share}/bigscreen-remote
config_dir=${XDG_CONFIG_HOME:-$HOME/.config}/bigscreen-remote
units=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
handler=org.kde.plasma.bigscreen.inputhandler

systemctl --user disable --now bigscreen-remote.service 2>/dev/null || true
rm -f "$units/bigscreen-remote.service" "$HOME/.local/bin/lights"
systemctl --user daemon-reload
rm -rf "$data"

if command -v busctl >/dev/null 2>&1 &&
   busctl --user set-property "$handler" /InputHandler "$handler" cecEnabled b true 2>/dev/null; then
    echo "Turned Bigscreen's own CEC back on."
fi
echo "Removed. Your config is still in $config_dir"
