#!/bin/sh
# Install or upgrade Bigscreen Remote from its latest release, with one line:
#
#   curl -fsSL https://raw.githubusercontent.com/Plasma-Bigscreen-Suite/bigscreen-remote/main/get.sh | sh
#
# Options are passed on to the release's install.sh, after "sh -s --":
#
#   curl -fsSL .../get.sh | sh -s -- --no-start
#
# BIGSCREEN_REMOTE_VERSION=v1.2.3 installs that release instead of the latest.
# Nothing here runs as root. Run it again to upgrade; the config is never overwritten.
set -eu

# All of it is in a function, so a download that stops halfway runs nothing.
main() {
    repo=Plasma-Bigscreen-Suite/bigscreen-remote
    version=${BIGSCREEN_REMOTE_VERSION:-}

    for tool in curl tar; do
        command -v "$tool" >/dev/null 2>&1 || { echo "get.sh needs $tool" >&2; exit 1; }
    done

    if [ -z "$version" ]; then
        # The page of the latest release redirects to that release, whose address ends in its tag.
        page=$(curl -fsSL -o /dev/null -w '%{url_effective}' "https://github.com/$repo/releases/latest") || page=
        case "$page" in
            */releases/tag/*) version=${page##*/} ;;
            *) echo "Cannot find the latest release of $repo. Is this computer online?" >&2; exit 1 ;;
        esac
    fi

    work=$(mktemp -d "${TMPDIR:-/tmp}/bigscreen-remote.XXXXXX")
    trap 'rm -rf "$work"' EXIT
    wheel=bigscreen_remote-${version#v}-py3-none-any.whl

    echo "Downloading Bigscreen Remote $version"
    curl -fsSL -o "$work/source.tar.gz" "https://github.com/$repo/archive/refs/tags/$version.tar.gz" &&
        curl -fsSL -o "$work/$wheel" "https://github.com/$repo/releases/download/$version/$wheel" || {
        echo "Cannot download release $version of $repo." >&2; exit 1; }

    mkdir "$work/source"
    tar -xzf "$work/source.tar.gz" -C "$work/source" --strip-components=1
    sh "$work/source/install.sh" --package "$work/$wheel" "$@"
}

main "$@"
