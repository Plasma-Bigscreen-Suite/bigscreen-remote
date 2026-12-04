# Bigscreen Remote: design

Date: 2026-12-04. Status: awaiting approval.

## Intent

The TV PC (KDE neon, Plasma 6 Bigscreen, Wayland) is driven by a cheap 2.4 GHz air remote whose
USB receiver (`1915:1025`, "XING WEI") shows up as a keyboard. Today three hand-written scripts
share the job, and the CEC half is broken:

| Today | Does | State on 2026-12-04 |
|---|---|---|
| `/usr/local/bin/cec-remote.py` (root) | Grabs the remote, volume/mute to CEC, power tap suspends | Running, but writes into a FIFO nobody reads |
| `cec.service` (root, `cec-client` on a FIFO) | Owns the Pulse-Eight adapter | `cec-client` exited: the port is locked by Bigscreen |
| `/usr/lib/systemd/system-sleep/cec-tv` (root) | TV standby before sleep, input reclaim after resume | Writes into the same dead FIFO |
| `~/.local/bin/remote-lights.py` | `KEY_COMPOSE` tap/hold cycles the lights | Running |
| `plasma-bigscreen-inputhandler` | Holds `/dev/ttyACM0` through libcec for TV-remote navigation | Running, holds the lock |

One user-level daemon replaces all of it: it owns the remote and the CEC adapter, and everything
the remote does is described in one config file.

## Goals

1. **Pass-through.** Home, Back, OK, arrows and every other unbound key behave exactly as now,
   including key repeat.
2. **Volume over CEC.** Volume up/down/mute never reach PC audio. They go to the TV, or to the
   audio system, or to whichever answers (configurable).
3. **Programmable buttons.** Any key can be marked programmable. A button is bound either
   globally or per app (by the focused window's app ID), never both: such a config fails to load
   with a clear error. Actions: send keys, run a command, send CEC. Adding an action type is one
   class and one registry entry.
4. **Wake.** If the TV is in standby, any press turns it on and makes this PC the active source;
   the press is swallowed. If the TV is on but on another input, a press reclaims the input and is
   swallowed.
5. **Own CEC.** The daemon is the only CEC controller on the PC. Home Assistant has no path of its
   own to the bus, so the daemon offers CEC to other local software over D-Bus.
6. **Robust.** A failure in CEC, KWin, D-Bus or the config never leaves the remote dead: the daemon
   degrades to plain pass-through, and if the daemon itself dies the kernel releases the grab.
7. **Testable without hardware.** All logic runs on macOS against fakes; CI gates 100% combined
   line coverage.

## Non-goals

- No dependency on Bigscreen Bridge. The bridge may later forward to this daemon (see `AGENTS.md`).
- No network listener. Local D-Bus only.
- No GUI or config editor.
- No support for IR-only buttons: a button that sends no evdev event cannot be bound.
- No general key remapper (keyd covers that).

## Anti-goals

- A press that does something different from what the config says because of a race.
- A stuck key (press forwarded, release lost) after a reload, wake, device unplug or shutdown.
- Swallowing presses when the TV's state is unknown. Unknown means pass through.
- D-Bus callers able to run arbitrary commands.
- Needing root at runtime.

## Constraints (verified on the TV)

- Python 3.12.3. `mediac` is in `input` and `dialout` and has an ACL on `/dev/uinput`: no root
  needed at runtime, and no udev rule to add on this machine.
- `mediac` has no passwordless sudo. Retiring the root services is a step the owner runs.
- `cec-client` (libcec 6.0.2) is installed; `python3-cec` is not.
- The remote exposes four useful nodes: keyboard (`input2`, arrows/Enter/`KEY_COMPOSE`), Consumer
  Control, System Control (power) and Mouse.
- `python-evdev` does not build on macOS, so it is imported in exactly one adapter module.
- Bridge conventions to match: Python 3.12+, setuptools, ruff (line length 110, rules
  `E F W I B UP SIM RUF ASYNC`), pytest + pytest-asyncio, `dbus-next==0.2.3`, systemd user unit
  bound to `graphical-session.target`, `install.sh`.

## Approaches

**CEC ownership.** (a) Home Assistant sends CEC: rejected, HA has no adapter of its own, so it
would loop back through this PC. (b) Keep Bigscreen's input handler as owner: rejected, it exposes
no CEC over D-Bus. (c) **Chosen: the daemon owns the adapter**, Bigscreen's `cecEnabled` is turned
off, and the daemon takes over TV-remote navigation and exposes CEC on D-Bus.

**Talking to the adapter.** (a) libcec Python bindings: needs a root `apt install` and a venv that
sees system packages; libcec runs in-process on its own threads, so a libcec crash is a daemon
crash. (b) **Chosen: one long-lived `cec-client` child process.** Already installed, restartable
when the USB link goes stale after sleep, and fakeable as a process that speaks lines of text.
Its weak point is that incoming frames are read from its log output; this is contained in one
parser, built from transcripts captured on the real TV.

**Config format.** YAML needs a dependency. **Chosen: TOML** (`tomllib` is in the standard
library).

## Architecture

One asyncio process, `bigscreen-remote`, package `bigscreen_remote` under `src/`.

```
 evdev nodes ──grab──▶ input ──▶ router ──▶ uinput (pass-through, key actions)
                                   │  ▲
              active app ◀─ kwin ──┘  │──▶ actions (keys / command / cec)
                                      │
        cec-client child ◀──▶ cec ──▶ tv (power, source, wake, volume)
                                      ▲
        session D-Bus ── api ─────────┘        system D-Bus ── sleep (logind)
```

| Module | Responsibility | Depends on |
|---|---|---|
| `keycodes` | Static name ↔ code table for `KEY_*`/`BTN_*` (no evdev import) | none |
| `config` | Parse and validate TOML into frozen dataclasses; all errors collected, each with its path | `keycodes`, `actions` |
| `actions` | `Action` protocol, registry, `KeysAction`, `CommandAction`, `CecAction` | ports |
| `router` | The state machine: per-key decisions, tap/hold, ramp, wake swallowing, stuck-key bookkeeping. No I/O, time injected | `config`, ports |
| `cec.frames` | Encode/decode CEC frames, opcodes, user-control codes | none |
| `cec.client` | Supervise `cec-client`: spawn, write commands, parse traffic lines, restart with backoff | `cec.frames` |
| `cec.tv` | TV model: power, active source, own address; wake, reclaim, standby, volume with fallback | `cec.client` |
| `ports` | `Protocol`s: `KeySource`, `KeySink`, `CecBus`, `AppTracker`, `Clock`, `CommandRunner` | none |
| `adapters.evdev_io` | The only module that imports `evdev`: discovery, grab, hotplug, uinput clones | `evdev` |
| `adapters.kwin` | Load the KWin script, receive the active app ID | `dbus-next` |
| `adapters.dbus_api` | `org.bigscreen.Remote` service | `dbus-next` |
| `adapters.sleep` | logind `PrepareForSleep` with a delay inhibitor | `dbus-next` |
| `daemon` | Wire everything, signals, config reload | all |
| `cli` | `run`, `check-config`, `keys` | `daemon`, `config` |

The router and `cec.tv` hold all the behaviour and touch nothing but ports, so they are tested
with fakes and a fake clock. Adapters are thin and tested by substituting the library they wrap.

## Behaviour

### Input

- Devices are matched by vendor and product ID. Every matching node with key or pointer events is
  grabbed, including System Control and Mouse.
- For each grabbed node the daemon creates one virtual device with the same capabilities, so the
  compositor sees the same kinds of device as before. Non-key events (pointer motion, scroll,
  `EV_MSC`) are forwarded verbatim and never count as a press.
- The receiver may be unplugged or re-enumerate after sleep. The daemon releases any keys it had
  forwarded as pressed, then rescans every 2 s until the device is back. If a grab fails because
  another process holds it, the log names the device and the daemon keeps retrying.
- On shutdown, reload and device loss, every key the daemon has pressed on a virtual device is
  released.

### Deciding what a key does

For each key press, first match wins:

1. **Wake gate.** TV confirmed in standby, or confirmed on another input, or a wake is in
   progress: swallow the press and start (or continue) the wake. See below.
2. **Volume/mute keys:** CEC volume, with ramp.
3. **Programmable button:** resolve the binding (global, else per app) and run it.
4. **Anything else:** forward press, repeats and release unchanged.

A decision is made at press time and holds for that key until its release, so a press and its
release always go the same way even if the TV state, the focused app or the config changes in
between.

### Repeat and long press

- **Pass-through keys:** the kernel's own repeat events are forwarded as they arrive. Nothing is
  re-timed.
- **Volume:** one step on press, then after `ramp_delay_ms` (default 400) one step every
  `ramp_period_ms` (default 300) until release. Kernel repeat events for these keys are ignored.
- **Programmable buttons:** a binding has a `tap` action, a `hold` action, or both.
  - Only `tap`: fires on press. No added latency.
  - Both, or only `hold`: `hold` fires once when the key has been down for `hold_ms` (default
    600); `tap` fires on release if that did not happen.
  - `repeat = true` on a `tap`-only binding re-fires the action on each kernel repeat event
    (default false).

### Programmable buttons and bindings

```toml
[buttons.lights]
key = "KEY_COMPOSE"
global = { tap = { command = ["lights", "cycle"] }, hold = { command = ["lights", "off"] } }

[buttons.star]
key = "KEY_F5"
default = { tap = { keys = ["KEY_LEFTMETA"] } }          # optional: apps not listed below
[buttons.star.apps."org.kde.vacuumtube"]
tap = { keys = ["KEY_LEFTCTRL", "KEY_F"] }
[buttons.star.apps."com.stremio.tv"]
tap = { cec = "tx 15:44:41" }
```

- A button has `global`, or `apps` (with optional `default`), never both. Violations fail the
  load: `buttons.star: has a global binding, so it cannot also have per-app bindings (remove
  "global" or remove "apps"/"default")`.
- Where nothing is set, a key does what it normally does (passed on, or volume for a volume key):
  a locally bound button pressed in an app with no entry and no `default`, and the short press of
  a button with only `hold`. (Changed on 2026-12-04; such presses used to do nothing.)
- Two buttons may not claim the same key. A volume key may be a button too; it changes the volume
  wherever the button sets nothing. (Changed on 2026-12-04; it used to be refused.)
- App ID is the focused window's desktop file name, falling back to its resource class, exactly
  as the bridge's `monitor.js` reports them. If the app ID is unknown (KWin script not loaded
  yet), only `default` applies.

### Actions

| Type | Config | Does |
|---|---|---|
| keys | `keys = ["KEY_LEFTCTRL", "KEY_F"]` | Press in order, release in reverse, on a dedicated virtual keyboard |
| command | `command = ["prog", "arg"]` | Start detached, no shell, with a timeout (default 10 s) after which it is killed; output goes to the journal |
| cec | `cec = "volup"` or `cec = "tx 15:44:41"` | One of a fixed set of named commands, or a raw frame |

An action that fails is logged and never stops the daemon. Actions for one button run in order;
a second trigger of the same button while its command is still running is dropped and logged.

### CEC

- The daemon runs `cec-client` as a recording device with OSD name from config, traffic logging
  on, and does not let it power devices on at start or off at exit.
- Outgoing: high-level commands (`on 0`, `standby 0`, `as`, `volup`, `voldown`, `mute`) and raw
  `tx` frames, written to its stdin through one serial queue.
- Incoming: traffic lines are parsed into frames. The TV model consumes Report Power Status,
  Active Source, Routing Change, Standby, Feature Abort and User Control Pressed/Released.
- Supervision: if the child exits or produces no reply to a ping for 60 s, it is killed and
  restarted with backoff (1 s doubling to 30 s). While CEC is down the TV state is `unknown`.
- **TV state.** Power is `on`, `standby` or `unknown`; active source is `self`, `other` or
  `unknown`. Both are updated from broadcasts as they arrive and by a poll every `poll_s` (default
  30). A state older than three polls becomes `unknown`.
- **Volume target.** `tv`, `audio` or `auto` (default). `auto` sends to the TV and switches to the
  audio system for the rest of the session if the TV answers with Feature Abort.
- **TV remote navigation.** User Control Pressed frames addressed to this PC are turned into key
  presses through a configurable table (default: arrows, Select→Enter, Exit→Back, Root
  Menu→Home), replacing what Bigscreen's CEC did. `enabled = false` turns it off.

### Wake and reclaim

- **TV in standby:** send power on and active source, swallow the press. The wake stays "in
  progress" until the TV reports `on` with this PC as source, or `wake_timeout_s` (default 15)
  passes. Presses during that window are swallowed too, so mashing a button while the TV boots
  does not navigate blind. Active source is re-sent at 2 s and 6 s, because the soundbar is known
  to take the input back.
- **TV on, other input:** send active source, swallow that one press.
- **State unknown, or CEC down:** nothing is swallowed. The press passes through, and if CEC is
  up a power query is sent so the next press is decided on fresh state.
- A swallowed press swallows its repeats and its release.

### Sleep

Replaces the root sleep hook, using logind on the system bus with a delay inhibitor.

- Before suspend: release held keys, send TV standby if `standby_tv_on_suspend` (default true).
- After resume: restart `cec-client`, power the TV on, make this PC active, run the configured
  `resume_commands` (for the existing DPMS off/on re-lock), then re-send active source on the
  configured schedule (default 2, 4, 8, 16, 32, 64 s apart).
- Power tap → suspend is not special: it is a default binding in the shipped config
  (`KEY_POWER`: tap runs `systemctl suspend`, hold sends `KEY_POWER` so KDE's menu still appears).

### D-Bus API

Session bus, name `org.bigscreen.Remote`, path `/org/bigscreen/Remote`.

| Member | Kind | Notes |
|---|---|---|
| `PowerOn()`, `Standby()`, `MakeActiveSource()` | method | |
| `VolumeUp()`, `VolumeDown()`, `Mute()` | method | Use the configured volume target |
| `SendCec(s frame)` | method | Raw frame, validated as hex bytes |
| `ReportActiveApp(s appId)` | method | Called by the KWin script |
| `Reload()` | method | Same as `SIGHUP` |
| `TvPower`, `ActiveSource`, `CecConnected`, `ActiveApp` | property | Change signals emitted |

No method runs a command or takes a path. If the name is already owned, the daemon exits with an
error (two instances would fight over the grab).

### Active app

A KWin script shipped in the package (`kwin/active-app.js`) calls `ReportActiveApp` on window
activation. The daemon loads it through `org.kde.KWin /Scripting` at start and reloads it when
KWin restarts. If KWin is unreachable the app ID is unknown and the daemon carries on.

### Config

- Path: `~/.config/bigscreen-remote/config.toml`, overridable with `--config`.
- Sections: `[device]`, `[timing]`, `[cec]`, `[cec.navigation]`, `[volume]`, `[wake]`, `[sleep]`,
  `[buttons.<name>]`.
- Validation reports every problem at once, each with its location. Unknown keys are errors.
- Reload on `SIGHUP`, on `Reload()`, and when the file changes (mtime polled every 2 s). A reload
  that fails validation keeps the running config and logs the errors. A successful reload
  releases held keys and cancels pending tap/hold timers first.
- `bigscreen-remote check-config [PATH]` validates and exits non-zero on error.
- `bigscreen-remote keys` prints the key name of every button pressed on the remote, so finding
  what a spare button sends does not need `evtest` or sudo.

### Install and migration

- `install.sh`: creates a venv under `~/.local/share/bigscreen-remote`, installs the package,
  writes a default config if none exists, installs and enables the systemd user unit
  (`Restart=on-failure`, `NoNewPrivileges=true`, bound to `graphical-session.target`), and sets
  Bigscreen's `cecEnabled` to false. Re-running upgrades in place and never overwrites the config.
- It checks group membership and `/dev/uinput` access and prints the exact fix if either is
  missing (a udev rule is shipped under `udev/` for machines that need it).
- It detects the old root services and prints the sudo commands to remove them; it does not run
  sudo itself. It stops and disables `remote-lights.service` (user-level) once the new daemon is
  running.
- `uninstall.sh` reverses it, including `cecEnabled`.

### Lights

The lights logic of `remote-lights.py` (HyperHDR, LedFx, WLED addresses) is specific to this
house, so it does not go in the daemon. It is ported to `contrib/lights/lights.py` with `cycle`
and `off` subcommands and a state file, and bound to `KEY_COMPOSE` in the shipped config.

## Testing

- **Unit** (`tests/unit`): `config`, `keycodes`, `actions`, `router`, `cec.frames`, `cec.tv`,
  with fakes for every port and a fake clock. Table-driven cases for the decision order and for
  every stuck-key path.
- **Component** (`tests/component`): `cec.client` against a fake `cec-client` executable that
  replays captured transcripts; `adapters.*` against substituted `evdev` and `dbus-next` objects;
  `daemon` wired end to end with fakes; `install.sh` in a temp home.
- **Hardware smoke** (`scripts/smoke-tv.sh`, run over SSH, not part of coverage): grab, forward,
  volume, wake from standby, reclaim, sleep/resume.
- Test-driven throughout: each behaviour gets a failing test first.
- CI: `shreyasajj/ci` `python-app.yml` caller with `unit` and `component` levels, gate
  `combined=100`, plus `automerge.yml`, `codeql-fix-prs.yml` and `dependabot.yml`. Conventional
  commits; no assistant attribution anywhere.

## Left to the builder

- Exact `cec-client` flags and traffic-line format: capture real transcripts on the TV first and
  build the parser from them.
- How this PC's own logical and physical address is learned (from `cec-client` output or from the
  daemon's own outgoing frames).
- The exact Bigscreen config file and key for `cecEnabled`.
- Internal names, dataclass shapes and how timers are scheduled.

## Open items for the owner

- Which key the second spare button sends. The capture so far shows `KEY_COMPOSE` only; nodes
  grabbed by the old root script were invisible to `evtest`. `bigscreen-remote keys` answers this
  once the old service is stopped.
- GitHub repository name and visibility.
