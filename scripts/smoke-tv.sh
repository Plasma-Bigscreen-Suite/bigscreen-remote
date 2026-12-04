#!/bin/sh
# A quick look at a running install on the TV: is the service up, does it hold the remote and the
# CEC adapter, and what does it know about the TV. Changes nothing.
set -u
name=org.bigscreen.Remote
path=/org/bigscreen/Remote

echo "== service"
systemctl --user is-active bigscreen-remote.service
echo "== last log lines"
journalctl --user -u bigscreen-remote.service -n 15 --no-pager
echo "== input devices (the remote's own nodes and their twins)"
grep -E '^N: Name=".*(bigscreen-remote|XING WEI)' /proc/bus/input/devices
echo "== CEC adapter held by"
fuser /dev/ttyACM0 2>&1 | sed 's/^/   /'
echo "== state on D-Bus"
for property in TvPower ActiveSource CecConnected ActiveApp; do
    printf '%s: ' "$property"
    busctl --user get-property "$name" "$path" "$name" "$property" 2>&1
done
echo "== old scripts still installed (should print nothing)"
ls /etc/systemd/system/cec-remote.service /etc/systemd/system/cec.service \
   /usr/local/bin/cec-remote.py /usr/lib/systemd/system-sleep/cec-tv 2>/dev/null
exit 0
