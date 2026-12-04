#!/bin/sh
# Remove Bigscreen Remote for the current user. The config is kept.
set -eu

data=${XDG_DATA_HOME:-$HOME/.local/share}/bigscreen-remote
config_dir=${XDG_CONFIG_HOME:-$HOME/.config}/bigscreen-remote
units=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
handler_dropin=app-org.kde.plasma.bigscreen.inputhandler@.service.d

systemctl --user disable --now bigscreen-remote-update.timer 2>/dev/null || true
systemctl --user disable --now bigscreen-remote.service 2>/dev/null || true
[ -x "$data/venv/bin/bigscreen-remote" ] && "$data/venv/bin/bigscreen-remote" settings --close 2>/dev/null || true
rm -f "$units/bigscreen-remote.service" "$HOME/.local/bin/lights"
rm -f "$units/bigscreen-remote-update.service" "$units/bigscreen-remote-update.timer"
rm -rf "$units/$handler_dropin"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/bigscreen-remote-settings.desktop"
systemctl --user daemon-reload
rm -rf "$data"

echo "Removed. Bigscreen's input handler comes back at the next login."
echo "Your config is still in $config_dir"
