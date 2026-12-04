#!/bin/sh
# Stands in for a venv's pip and bigscreen-remote: records the call; "check-config" exits with
# STUB_CHECK_EXIT.
tool=$(basename "$0")
echo "$tool $*" >> "$STUB_LOG"
if [ "$tool" = bigscreen-remote ] && [ "${1:-}" = check-config ]; then
    exit "${STUB_CHECK_EXIT:-0}"
fi
exit 0
