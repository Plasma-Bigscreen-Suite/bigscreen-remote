#!/bin/sh
# Stands in for curl in the get.sh tests: records the call, and serves files from STUB_SERVED by
# the last part of the URL. Asked where "releases/latest" leads, it answers with STUB_LATEST.
# Like GitHub, it answers for the repository's address and for the address it moved from, and
# the latest release's page always ends up at the repository's address.
echo "curl $*" >> "$STUB_LOG"
out=
previous=
for arg in "$@"; do
    [ "$previous" = -o ] && out=$arg
    previous=$arg
    url=$arg
done
case "$url" in
    https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/*) ;;
    https://github.com/shreyasajj/bigscreen-remote/*) ;;
    *) exit 22 ;;
esac
case "$url" in
    */releases/latest)
        [ -n "${STUB_LATEST:-}" ] || { echo "https://github.com/login"; exit 0; }
        echo "https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases/tag/$STUB_LATEST"; exit 0 ;;
esac
[ -f "$STUB_SERVED/${url##*/}" ] || exit 22
cp "$STUB_SERVED/${url##*/}" "$out"
