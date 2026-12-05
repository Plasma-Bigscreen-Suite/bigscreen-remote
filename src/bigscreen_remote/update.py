"""Installs a newer release, when there is one. A timer runs this once a day.

The work is done by get.sh, the same script as the one-line install; this only decides whether
to run it."""

import re
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.request import urlopen

LATEST = "https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases/latest"


def newer(one: str, other: str) -> bool:
    """Whether version `one` is later than `other`. Only the leading numbers count, so a build
    from a checkout ("0.3.0.dev4") is not older than the release it is on the way to."""

    def numbers(version: str) -> list[int]:
        found = re.match(r"\d+(\.\d+)*", version)
        return [int(part) for part in found.group().split(".")] if found else []

    a, b = numbers(one), numbers(other)
    if not a or not b:
        return False
    width = max(len(a), len(b))
    return a + [0] * (width - len(a)) > b + [0] * (width - len(b))


def latest(opener: Callable[..., Any] = urlopen) -> str:
    """The tag of the latest release: its page redirects to an address that ends in the tag."""
    with opener(LATEST, timeout=20) as page:
        address = page.url
    if "/releases/tag/" not in address:
        raise RuntimeError("cannot find the latest release of Bigscreen Remote")
    return address.rsplit("/", 1)[1]


def run(
    *,
    installed: str,
    latest: Callable[[], str],
    app_open: Callable[[], bool],
    get: Path,
    runner: Callable[..., Any] = subprocess.run,
    environ: Mapping[str, str],
    say: Callable[[str], None],
) -> bool:
    """Install the latest release if it is newer than this one. True if it was installed."""
    tag = latest()
    if not newer(tag.removeprefix("v"), installed):
        say(f"{installed} is the latest version")
        return False
    if app_open():
        # An install closes the app, which would throw away what is being set up in it.
        say(f"{tag} is out, but Remote Settings is open; trying again tomorrow")
        return False
    if not get.exists():
        raise RuntimeError(f"{get} is missing, so this install cannot update itself; run get.sh once")
    say(f"Installing {tag} ({installed} is installed)")
    done = runner(["sh", str(get)], env={**environ, "BIGSCREEN_REMOTE_VERSION": tag}, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"installing {tag} failed (exit code {done.returncode})")
    return True
