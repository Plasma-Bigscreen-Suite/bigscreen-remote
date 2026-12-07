#!/usr/bin/env python3
"""Ambient light control for one button of the remote.

    lights cycle   HyperHDR -> LedFx -> HyperHDR ...; from off, back to HyperHDR
    lights off     stop both sources and switch every WLED strip off

Bound in the Bigscreen Remote config as:

    [buttons.lights]
    key = "KEY_COMPOSE"
    global = { tap = { command = ["lights", "cycle"] }, hold = { command = ["lights", "off"] } }

Addresses come from ~/.config/bigscreen-remote/lights.toml (see lights.example.toml). The current
state is remembered in ~/.local/state/bigscreen-remote/lights, to know what comes next in the cycle.

LedFx's API can only toggle its pause, and LedFx may have been restarted (paused) since the last
run, so the script reads whether LedFx is paused and toggles only when that differs from what the
new state wants. On every change LedFx is made to match: paused unless the new state is "ledfx".
If LedFx cannot be read, the remembered state is trusted instead."""

import json
import os
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

# state -> (HyperHDR drives the strips, LedFx drives the strips); the strips are on unless "off".
STATES = {"hyperhdr": (True, False), "ledfx": (False, True), "off": (False, False)}
NEXT = {"hyperhdr": "ledfx", "ledfx": "hyperhdr", "off": "hyperhdr"}
TIMEOUT_S = 3


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "bigscreen-remote" / "lights.toml"


def state_path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "bigscreen-remote" / "lights"


def read_json(url: str):
    """GET `url` and return its parsed JSON body, or None (after printing why) when that fails."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=TIMEOUT_S) as reply:
            return json.loads(reply.read())
    except (OSError, ValueError) as error:
        print(f"lights: {url}: {error}", file=sys.stderr)
        return None


def request(url: str, method: str, body: dict | None = None) -> None:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    try:
        urllib.request.urlopen(
            urllib.request.Request(url, data=data, method=method, headers=headers), timeout=TIMEOUT_S
        ).read()
    except OSError as error:
        print(f"lights: {url}: {error}", file=sys.stderr)


class Lights:
    def __init__(self, config: dict, send=None, sleep=None, fetch=None) -> None:
        self.config = config
        self.send = send or request
        self.fetch = fetch or read_json
        self.sleep = sleep or time.sleep
        self.gap = float(config.get("switch_gap_s", 0.15))

    def hyperhdr(self, on: bool) -> None:
        body = {"command": "componentstate", "componentstate": {"component": "ALL", "state": on}}
        self.send(self.config["hyperhdr"], "POST", body)

    def ledfx(self, on: bool, was_on: bool) -> None:
        """Make LedFx play (`on`) or pause. `was_on` is the remembered state, used only when
        LedFx's own state cannot be read. Its API has no "set": a PUT toggles the pause."""
        url = self.config["ledfx"].rstrip("/") + "/virtuals"
        answer = self.fetch(url)
        paused = answer.get("paused") if isinstance(answer, dict) else None
        playing = not paused if isinstance(paused, bool) else was_on
        if playing != on:
            self.send(url, "PUT")

    def power(self, on: bool) -> None:
        for host in self.config.get("wled", []):
            self.send(f"http://{host}/json/state", "POST", {"on": on})

    def apply(self, old: str | None, new: str) -> None:
        """Move from state `old` (None: unknown, as after boot) to `new`."""
        # After boot the strips are on, LedFx is paused, and HyperHDR's state is not known.
        had_h, had_l = STATES[old] if old else (False, False)
        had_power = old != "off"
        want_h, want_l = STATES[new]
        want_power = new != "off"
        # Stop whatever should no longer drive the strips.
        if had_h and not want_h:
            self.hyperhdr(False)
        # LedFx is checked on every change, not only when the remembered state says it ran: it is
        # restarted paused after a wake, and may have been started by hand.
        if not want_l:
            self.ledfx(False, had_l)
        # Wake the strips before a new source starts writing.
        if want_power and not had_power:
            self.power(True)
            self.sleep(self.gap)
        starting = (want_h and not had_h) or (want_l and not had_l)
        if starting:
            self.sleep(self.gap)  # let the old source's last frame clear
        if want_h and not had_h:
            self.hyperhdr(True)
        if want_l:
            self.ledfx(True, had_l)
        # Going off: blank every strip once the sources have stopped.
        if not want_power and had_power:
            self.power(False)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args not in (["cycle"], ["off"]):
        print("usage: lights cycle|off", file=sys.stderr)
        return 2
    try:
        config = tomllib.loads(config_path().read_text())
    except (OSError, tomllib.TOMLDecodeError) as error:
        print(f"lights: {config_path()}: {error}", file=sys.stderr)
        return 1
    path = state_path()
    old = path.read_text().strip() if path.exists() else None
    if old not in STATES:
        old = None
    new = "off" if args == ["off"] else NEXT[old or "off"]
    Lights(config).apply(old, new)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new + "\n")
    print(f"lights: {old or 'unknown'} -> {new}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
