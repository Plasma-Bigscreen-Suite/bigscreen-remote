#!/bin/sh
# Install or upgrade Bigscreen Remote from its latest release, with one line:
#
#   curl -fsSL https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases/latest/download/get.sh | sh
#
# Options are passed on to the release's install.sh, after "sh -s --":
#
#   curl -fsSL .../get.sh | sh -s -- --no-start
#
# BIGSCREEN_REMOTE_VERSION=v1.2.3 installs that release instead of the latest.
# Nothing here runs as root. Every download is checked against the release's SHA256SUMS before
# anything is unpacked or run. Run it again to upgrade; the config is never overwritten.
set -eu

# All of it is in a function, so a download that stops halfway runs nothing.
main() {
    repo=Plasma-Bigscreen-Suite/bigscreen-remote
    version=${BIGSCREEN_REMOTE_VERSION:-}

    for tool in curl tar sha256sum; do
        command -v "$tool" >/dev/null 2>&1 || { echo "get.sh needs $tool" >&2; exit 1; }
    done

    if [ -z "$version" ]; then
        # The page of the latest release redirects to that release, whose address ends in its tag.
        page=$(curl --proto '=https' -fsSL -o /dev/null -w '%{url_effective}' "https://github.com/$repo/releases/latest") || page=
        case "$page" in
            */releases/tag/*) version=${page##*/} ;;
            *) echo "Cannot find the latest release of $repo. Is this computer online?" >&2; exit 1 ;;
        esac
    fi
    case "${version#v}" in
        '' | *[!0-9.]* | .* | *. | *..*) echo "Not a release: $version" >&2; exit 1 ;;
    esac

    work=$(mktemp -d "${TMPDIR:-/tmp}/bigscreen-remote.XXXXXX")
    trap 'rm -rf "$work"' EXIT
    tree=bigscreen-remote-${version#v}
    wheel=bigscreen_remote-${version#v}-py3-none-any.whl

    echo "Downloading Bigscreen Remote $version"
    for file in SHA256SUMS "$tree.tar.gz" "$wheel"; do
        curl --proto '=https' -fsSL -o "$work/$file" "https://github.com/$repo/releases/download/$version/$file" || {
            echo "Cannot download $file of release $version of $repo; nothing was installed." >&2; exit 1; }
    done
    for file in "$tree.tar.gz" "$wheel"; do
        grep "  $file\$" "$work/SHA256SUMS" >>"$work/wanted" || {
            echo "$file is not listed in the SHA256SUMS of $version; nothing was installed." >&2; exit 1; }
    done
    (cd "$work" && sha256sum -c --quiet wanted) >/dev/null 2>&1 || {
        echo "The downloads do not match the SHA256SUMS of $version; nothing was installed." >&2; exit 1; }

    mkdir "$work/source"
    tar -xzf "$work/$tree.tar.gz" -C "$work/source" --strip-components=1
    sh "$work/source/install.sh" --package "$work/$wheel" "$@"
}

main "$@"
