#!/bin/sh
# Record what cec-client prints on this machine, as a fixture for the parser tests.
#
#   scripts/capture-cec.sh safe > session.txt     queries only; the TV is not switched
#   scripts/capture-cec.sh full > session.txt     also volume, standby and power on: the TV
#                                                 goes off and comes back on
#
# Stop bigscreen-remote first and make sure nothing else holds the adapter (Bigscreen's own CEC
# must be off): only one program can open it.
set -eu
mode=${1:-safe}
name=${CEC_OSD_NAME:-Bigscreen}
{
    sleep 6
    echo "pow 0"; sleep 2
    echo "scan"; sleep 15
    echo "tx 1f:85"; sleep 3
    if [ "$mode" = full ]; then
        echo "as"; sleep 3
        echo "volup"; sleep 2
        echo "voldown"; sleep 2
        echo "tx 10:44:41"; sleep 1
        echo "tx 10:45"; sleep 2
        echo "standby 0"; sleep 8
        echo "pow 0"; sleep 3
        echo "on 0"; sleep 10
        echo "pow 0"; sleep 3
        echo "as"; sleep 3
    fi
    echo "q"
} | cec-client -t r -o "$name" -d 8
