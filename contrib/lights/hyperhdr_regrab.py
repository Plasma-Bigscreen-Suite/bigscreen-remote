#!/usr/bin/env python3
"""Restart HyperHDR's video capture once, after the screen has come up.

    hyperhdr-regrab

HyperHDR runs as a system service and opens the HDMI capture stick while the computer is still
booting, in the same second the compositor switches the HDMI output on. A MacroSilicon MS2109
stick started then stays out of step with the picture (it is cut in pieces that wander) until its
stream is started again. This waits for HyperHDR's API and for the picture to settle, then
switches HyperHDR's video grabber off and on: what a wake from suspend or a press of the lights
button does. It leaves HyperHDR alone when it, or its grabber, is switched off.

Run by hyperhdr-regrab.service, a systemd user unit ordered after the compositor. The address is
`hyperhdr` in ~/.config/bigscreen-remote/lights.toml; `regrab_settle_s` (8) and `regrab_wait_s`
(60) there change the waits. See README.md next to this script."""

import json
import os
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

TIMEOUT_S = 3
PROBE_GAP_S = 1.0
OFF_S = 1.0


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "bigscreen-remote" / "lights.toml"


def call(url: str, body: dict):
    """POST `body` to HyperHDR's JSON API and return the parsed answer, or None when that fails."""
    data = json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    try:
        with urllib.request.urlopen(
            urllib.request.Request(url, data=data, method="POST", headers=headers), timeout=TIMEOUT_S
        ) as reply:
            return json.loads(reply.read())
    except (OSError, ValueError):
        return None


def components(answer) -> dict[str, bool]:
    """Component name -> enabled, from a `serverinfo` answer; empty when it is not one."""
    info = answer.get("info") if isinstance(answer, dict) else None
    listed = info.get("components") if isinstance(info, dict) else None
    if not isinstance(listed, list):
        return {}
    return {
        entry["name"]: entry["enabled"]
        for entry in listed
        if isinstance(entry, dict)
        and isinstance(entry.get("name"), str)
        and isinstance(entry.get("enabled"), bool)
    }


def regrab(config: dict, send=None, sleep=None) -> str:
    """Do it; returns what happened, for the log."""
    send = send or call
    sleep = sleep or time.sleep
    url = config["hyperhdr"]
    for _ in range(max(1, round(float(config.get("regrab_wait_s", 60)) / PROBE_GAP_S))):
        if components(send(url, {"command": "serverinfo"})):
            break
        sleep(PROBE_GAP_S)
    else:
        return "HyperHDR did not answer"
    sleep(float(config.get("regrab_settle_s", 8)))
    # Read again: the lights button may have switched HyperHDR off while the picture settled.
    state = components(send(url, {"command": "serverinfo"}))
    if not (state.get("ALL") and state.get("VIDEOGRABBER")):
        return "HyperHDR or its video grabber is off: left alone"
    for on in (False, True):
        send(url, {"command": "componentstate", "componentstate": {"component": "VIDEOGRABBER", "state": on}})
        if not on:
            sleep(OFF_S)
    return "video grabber restarted"


def main() -> int:
    try:
        config = tomllib.loads(config_path().read_text())
        config["hyperhdr"] = str(config["hyperhdr"])
    except (OSError, tomllib.TOMLDecodeError, KeyError) as error:
        print(f"hyperhdr-regrab: {config_path()}: {error!r}", file=sys.stderr)
        return 1
    print(f"hyperhdr-regrab: {regrab(config)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
