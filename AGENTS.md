# Bigscreen Remote: notes for agents

A user-level daemon for a Plasma Bigscreen TV PC. It grabs a USB air remote, passes keys through,
sends volume over HDMI-CEC, runs programmable buttons, wakes the TV on any press and owns the CEC
adapter. Design: `docs/superpowers/specs/2026-12-04-bigscreen-remote-design.md`. Plan:
`docs/superpowers/plans/2026-12-04-bigscreen-remote.md`.

## Rules

- Use conventional commit messages (`feat:`, `fix:`, `docs:` ...); they drive releases.
- Never mention Claude, Claude Code or Anthropic in commits, pull requests, code or docs. Do not add
  `Co-Authored-By` lines or "Generated with" lines.
- Third-party actions are pinned to a full commit SHA and run on node24.
- Reporting stays read-only: report jobs read and comment, they never change the repository.
- Python `>=3.12`: the TV runs 3.12.3. No syntax or standard library newer than 3.12.
- Runtime dependencies are `evdev` (Linux only) and `dbus-next==0.2.3`. Add nothing else.
- `import evdev` appears only in `src/bigscreen_remote/adapters/evdev_io.py`, inside functions.
  Everything else must import and run on macOS.
- Test first. Every behaviour has a test that failed before its code was written.
- 100% line coverage of `src/bigscreen_remote`, combined over `tests/unit` and `tests/component`;
  CI gates it. No `# pragma: no cover` except on `if __name__ == "__main__":`.
- Tests need no hardware, no D-Bus session and no `/dev/uinput`. Fake the evdev, uinput, CEC and
  KWin layers (`tests/fakes.py`, `tests/fixtures/`).
- No root at runtime, and no script runs `sudo`. No network listener.
- The daemon must fail open: a failure in CEC, KWin, D-Bus or the config leaves the remote working
  as a plain keyboard. A key forwarded as pressed is always released, exactly once.
- The CI workflows come from `shreyasajj/ci` at `@latest`. Change shared behaviour there, not here.

## Layout

```
src/bigscreen_remote/
  keycodes.py   name <-> code table (no evdev import)
  ports.py      Protocols and small shared types
  actions.py    action specs, parser registry, ActionRunner
  config.py     TOML -> frozen dataclasses, validation
  router.py     key decision state machine (no I/O, time injected)
  cec/          frames (codec), client (cec-client supervisor), tv (TV model)
  adapters/     evdev_io, kwin, dbus_api, sleep
  kwin/         active-app.js, the KWin script
  daemon.py     wiring, signals, reload
  cli.py        run, check-config, keys
tests/unit       pure logic, with fakes and a fake clock
tests/component  adapters, the daemon end to end, the installer
config/         the example config, installed as the default
systemd/ udev/  the user service unit; a uinput rule for machines that need one
contrib/lights  the house's ambient-light script (outside the package and the coverage gate)
scripts/        capture-cec.sh (record cec-client output), smoke-tv.sh (inspect a live install)
install.sh uninstall.sh
```

## Commands

```
pip install -e ".[test]"
python -m pytest                                  # everything
python -m pytest --cov --cov-report=term-missing  # must report 100%
ruff check . && ruff format --check .
```

## Changes needed outside this repository

Nothing here is done by this repository's code or CI. Tick each when it is done.

On the TV, as root (the SSH user has no passwordless sudo):

Run these one line at a time. Each is a single command: never paste a command that wraps onto a
second line, because the shell runs the second line as a program of its own.

```sh
sudo systemctl disable --now cec-remote.service cec.service
sudo rm -f /etc/systemd/system/cec-remote.service /etc/systemd/system/cec.service
sudo rm -f /usr/local/bin/cec-remote.py /usr/lib/systemd/system-sleep/cec-tv /run/cec.fifo
sudo systemctl daemon-reload
```

State on 2026-12-04: all four lines have been run; the old root units and scripts are gone.

The daemon cannot grab the remote while `cec-remote.py` holds it, and cannot open the CEC adapter
while anything else has `/dev/ttyACM0` locked.

On the TV, as the desktop user:

- [x] Stop and disable `remote-lights.service` (`install.sh` did it on 2026-12-04).
- [ ] Remove `~/.local/bin/remote-lights.py` (its job moves to `contrib/lights/lights.py`, bound
      in the config).
- [ ] Make `plasma-bigscreen-inputhandler` let go of the CEC adapter. See the first open item:
      the `cecEnabled` property that `install.sh` sets does not do it.
- [x] Create `~/.config/bigscreen-remote/lights.toml` from `contrib/lights/lights.example.toml`
      with the HyperHDR, LedFx and WLED addresses that `remote-lights.py` had hard-coded.
- [ ] `keyd` is installed but inactive, with a config for the same remote (`/etc/keyd/default.conf`).
      Leave it disabled or remove it.

In `shreyasajj/bigscreen-bridge`:

- [ ] Add an optional adapter that forwards TV power, active source and volume to
      `org.bigscreen.Remote` on the session bus when that name is present. The bridge must keep
      working without it.
- [ ] Update `docs/phase-power-priority-plan.md`: it says Home Assistant owns CEC through its own
      integration. Home Assistant has no path to the bus; this daemon owns the adapter.

In `shreyasajj/ha-bigscreen-bridge`:

- [ ] Expose TV power, active source and volume from the bridge's new adapter.
- [ ] Remove any reliance on a separate Home Assistant CEC integration for this TV.

On GitHub:

- [ ] Run `shreyasajj/ci`'s `scripts/setup_repo.py shreyasajj/bigscreen-remote` (dry run first,
      then `--apply`) with `CI_APP_ID` and `CI_APP_PRIVATE_KEY_FILE` set, for the ruleset,
      auto-merge and the Dependabot secrets.

## Open items

- **The daemon cannot open the CEC adapter on the TV, and the owner has to choose the way out.**
  `plasma-bigscreen-inputhandler` opens `/dev/ttyACM0` at startup whatever its settings say.
  Its `cecEnabled` property (`CecEnabled=false` in `~/.config/plasma-bigscreen-inputhandlerrc`)
  only stops it turning CEC keys into input; checked on 2026-12-04 by restarting the handler with
  the setting off. Nothing on its D-Bus interface closes the adapter. The daemon then logs
  `cec-client exited: unable to open the device on port /dev/ttyACM0`, keeps retrying, and
  drops volume presses. Two ways out:
  1. Keep the handler from running (it starts from
     `/usr/share/applications/org.kde.plasma.bigscreen.inputhandler.desktop`). The daemon then
     works as built. Bigscreen loses its gamepad support and its own handling of the TV remote;
     the daemon's `cec.navigation` covers the TV remote.
  2. Leave the handler alone and add a second CEC backend that calls it over D-Bus
     (`org.kde.plasma.bigscreen.inputhandler`, object `/InputHandler`): `sendVolumeUp`,
     `sendVolumeDown`, `sendMuteToggle`, `sendStandby`, `sendImageViewOn`, `sendActiveSource`,
     `queryDevicePowerStatus`, `queryActiveSource`, `isActiveSource`. It has no raw frames, so
     `cec = "tx ..."` actions and the audio-system fallback would not work, and no signals, so
     power and input are only known by polling.
  The design chose daemon-owned CEC partly on the wrong belief that the handler exposes no CEC
  over D-Bus.
- `cec-client`'s output format is taken from libcec's documented behaviour, with made-up
  transcripts in `tests/fixtures/cec/`. Capture real ones on the TV with
  `scripts/capture-cec.sh` and add them as fixtures.
- The hardware checks of the plan's last task: on 2026-12-04 the service was started on the TV
  for a minute. It grabbed all four nodes of the remote, made its clones, loaded the KWin script,
  reported `plasmashell` as the active app and answered on D-Bus. Everything that needs CEC, and
  the checks that need someone holding the remote, are still to do. The service is installed but
  stopped and not enabled.

- The key name of the second spare button on the remote. `KEY_COMPOSE` is confirmed for one.
  Find the other with `bigscreen-remote keys` once the old root service is stopped.
