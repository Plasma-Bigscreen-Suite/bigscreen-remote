#!/bin/sh
# Stands in for python3, systemctl, busctl, cec-client and sudo in the installer tests: records
# how it was called. As "python3 -m venv DIR" it also fills DIR/bin with stand-ins for pip and
# bigscreen-remote.
echo "$(basename "$0") $*" >> "$STUB_LOG"
case "$(basename "$0") $*" in
    "python3 -m venv "*)
        mkdir -p "$3/bin"
        cp "$STUB_VENV_TOOL" "$3/bin/pip"
        cp "$STUB_VENV_TOOL" "$3/bin/bigscreen-remote"
        chmod +x "$3/bin/pip" "$3/bin/bigscreen-remote" ;;
    "busctl "*) exit "${STUB_BUSCTL_EXIT:-0}" ;;
esac
exit 0
