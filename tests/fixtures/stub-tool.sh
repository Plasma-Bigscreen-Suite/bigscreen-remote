#!/bin/sh
# Stands in for python3, systemctl, busctl, cec-client, sudo, qml6 and qtpaths6 in the installer
# tests: records how it was called. As "python3 -m venv DIR" it also fills DIR/bin with stand-ins
# for pip and bigscreen-remote; as "qtpaths6 --query QT_INSTALL_QML" it prints $STUB_QT_QML.
echo "$(basename "$0") $*" >> "$STUB_LOG"
case "$(basename "$0") $*" in
    "python3 -m venv "*)
        mkdir -p "$3/bin"
        cp "$STUB_VENV_TOOL" "$3/bin/pip"
        cp "$STUB_VENV_TOOL" "$3/bin/bigscreen-remote"
        chmod +x "$3/bin/pip" "$3/bin/bigscreen-remote" ;;
    "qtpaths6 --query QT_INSTALL_QML")
        echo "${STUB_QT_QML:-}" ;;
esac
exit 0
