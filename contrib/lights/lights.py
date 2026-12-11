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
If LedFx cannot be read, the remembered state is trusted instead.

A paused LedFx still renders every effect and analyses the sound; it only stops sending. With
`ledfx_service` in lights.toml (a systemd user unit) the script stops that unit instead of pausing
it, and starts it, waits for its API and unpauses it when the new state is "ledfx". While LedFx
should run, the file $XDG_RUNTIME_DIR/bigscreen-remote/lights-ledfx exists, so the unit can refuse
to start at boot or after a wake when nothing wants it. See README.md next to this script."""

import json
import os
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

# state -> (HyperHDR drives the strips, LedFx drives the strips); the strips are on unless "off".
STATES = {"hyperhdr": (True, False), "ledfx": (False, True), "off": (False, False)}
NEXT = {"hyperhdr": "ledfx", "ledfx": "hyperhdr", "off": "hyperhdr"}
TIMEOUT_S = 3
SYSTEMCTL_TIMEOUT_S = 20
PROBE_GAP_S = 0.25


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "bigscreen-remote" / "lights.toml"


def state_path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "bigscreen-remote" / "lights"


def flag_path() -> Path:
    """Exists while LedFx should run. Under the runtime folder, so it is gone after a reboot."""
    base = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(base) / "bigscreen-remote" / "lights-ledfx"


def read_json(url: str, quiet: bool = False):
    """GET `url` and return its parsed JSON body, or None (after printing why) when that fails.
    `quiet` leaves the reason out: for asking again and again while a service starts."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=TIMEOUT_S) as reply:
            return json.loads(reply.read())
    except (OSError, ValueError) as error:
        if not quiet:
            print(f"lights: {url}: {error}", file=sys.stderr)
        return None


def systemctl(verb: str, unit: str) -> None:
    """Run `systemctl --user VERB UNIT`; a failure is printed, never raised."""
    try:
        done = subprocess.run(
            ["systemctl", "--user", verb, unit],
            capture_output=True,
            text=True,
            timeout=SYSTEMCTL_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        print(f"lights: systemctl {verb} {unit}: {error}", file=sys.stderr)
        return
    if done.returncode != 0:
        print(f"lights: systemctl {verb} {unit}: {done.stderr.strip()}", file=sys.stderr)


def set_flag(on: bool) -> None:
    path = flag_path()
    try:
        if on:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        else:
            path.unlink(missing_ok=True)
    except OSError as error:
        print(f"lights: {path}: {error}", file=sys.stderr)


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
    def __init__(self, config: dict, send=None, sleep=None, fetch=None, unit=None, flag=None) -> None:
        self.config = config
        self.send = send or request
        self.fetch = fetch or read_json
        # Asks without printing why not: LedFx's API takes a few seconds to come up.
        self.probe = fetch or (lambda url: read_json(url, quiet=True))
        self.sleep = sleep or time.sleep
        self.unit = unit or systemctl
        self.flag = flag or set_flag
        self.gap = float(config.get("switch_gap_s", 0.15))
        self.service = str(config.get("ledfx_service", "")).strip()
        self.start_wait = float(config.get("ledfx_start_wait_s", 15))

    def hyperhdr(self, on: bool) -> None:
        body = {"command": "componentstate", "componentstate": {"component": "ALL", "state": on}}
        self.send(self.config["hyperhdr"], "POST", body)

    def ledfx(self, on: bool, was_on: bool) -> None:
        """Make LedFx play (`on`) or pause. `was_on` is the remembered state, used only when
        LedFx's own state cannot be read. Its API has no "set": a PUT toggles the pause."""
        url = self.config["ledfx"].rstrip("/") + "/virtuals"
        if self.service and not on:
            # Stopped, not paused: a paused LedFx goes on rendering and listening.
            self.flag(False)
            self.unit("stop", self.service)
            return
        if self.service:
            self.flag(True)
            self.unit("start", self.service)
            answer = self.started(url)
            if answer is None:
                return  # not up: there is nothing to unpause
        else:
            answer = self.fetch(url)
        paused = answer.get("paused") if isinstance(answer, dict) else None
        playing = not paused if isinstance(paused, bool) else was_on
        if playing != on:
            self.send(url, "PUT")

    def started(self, url: str):
        """LedFx's answer once its API is up, or None when it is not within `ledfx_start_wait_s`."""
        for _ in range(max(1, round(self.start_wait / PROBE_GAP_S))):
            answer = self.probe(url)
            if isinstance(answer, dict):
                return answer
            self.sleep(PROBE_GAP_S)
        print(f"lights: {self.service} did not answer on {url}", file=sys.stderr)
        return None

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
