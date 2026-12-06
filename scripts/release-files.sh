#!/bin/sh
# Adds the release's install files to a folder that already holds its wheel and sdist:
#
#   sh scripts/release-files.sh 1.2.3 dist
#
# bigscreen-remote-<version>.tar.gz (what install.sh needs besides the wheel), get.sh, and
# SHA256SUMS over every file in the folder. get.sh checks the first two downloads against it.
set -eu

version=${1:?usage: release-files.sh VERSION FOLDER}
out=${2:?usage: release-files.sh VERSION FOLDER}
case "$version" in
    '' | *[!0-9.]* | .* | *. | *..*) echo "Not a version: $version" >&2; exit 2 ;;
esac
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
tree=bigscreen-remote-$version
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/$tree"
for name in install.sh uninstall.sh get.sh config contrib systemd ui udev; do
    cp -R "$root/$name" "$stage/$tree/"
done
mkdir -p "$out"
tar -czf "$out/$tree.tar.gz" -C "$stage" "$tree"
cp "$root/get.sh" "$out/get.sh"
(cd "$out" && rm -f SHA256SUMS && sha256sum -- * >"$stage/SHA256SUMS" && mv "$stage/SHA256SUMS" SHA256SUMS)
cat "$out/SHA256SUMS"
