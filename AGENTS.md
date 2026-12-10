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
  `tests/component/test_real_bus.py` starts its own private `dbus-daemon`, with no service files,
  and is skipped where there is none. `tests/component/test_back_bus.py` does the same with one
  service file of its own, for a stand-in Assist that only records being started, and
  `tests/component/test_activation.py` with one for a stand-in Glance (`tests/fixtures/glance_stub.py`).
- No root at runtime, and no script runs `sudo`. No network listener.
- The daemon must fail open: a failure in CEC, KWin, D-Bus or the config leaves the remote working
  as a plain keyboard. A key forwarded as pressed is always released, exactly once.
- The CI workflows come from `shreyasajj/ci` at `@latest`. Change shared behaviour there, not here.
- Every merged change is installed on televisions by the nightly update, unattended. A config
  that an earlier release accepted must keep its meaning, and the settings app must write back
  everything it reads: what it does not edit (`[state.NAME]`, a button's `when` list) it keeps.
- The repository is `Plasma-Bigscreen-Suite/bigscreen-remote`. `get.sh`, `update.py`, the app and
  the README name it; `tests/unit/test_update.py` checks that they agree.

## Layout

```
src/bigscreen_remote/
  keycodes.py   name <-> code table (no evdev import)
  ports.py      Protocols and small shared types
  actions.py    action specs, parser registry, ActionRunner
  busnames.py   the syntax of D-Bus names, for the dbus action and [state.NAME] tables
  config.py     TOML -> frozen dataclasses, validation
  tomlwriter.py writes TOML (the standard library only reads it)
  presets.py    ready-made actions for the settings app; data/presets.toml, data/defaults.toml
  apps.py       installed applications, from desktop files
  settings.py   what the settings app reads and changes; validates, then replaces config.toml
  settings_app.py  what the app's tile runs: opens the app, or has KWin bring back the open copy
  update.py     the nightly update: runs get.sh when a newer release is out
  router.py     key decision state machine (no I/O, time injected)
  cec/          frames (codec), client (cec-client supervisor), tv (TV model)
  adapters/     evdev_io, kwin, dbus_api, sleep, bus_calls (the dbus action), states (the
                properties a button's `when` list tests)
  back.py       Back's routing: the state tables and `when` entries the settings app's switch writes
  kwin/         active-app.js, the KWin script; focus-previous.js, run once to bring back an app
  daemon.py     wiring, signals, reload
  cli.py        run, check-config, keys
tests/unit       pure logic, with fakes and a fake clock
tests/component  adapters, the daemon end to end, the installer
config/         the example config, installed as the default
systemd/ udev/  the user service unit; a uinput rule for machines that need one
ui/             the Remote Settings app: QML run by qml6, no rules of its own (outside the coverage gate).
                Main.qml (Qt Quick only: window, palette, backend; a message page when KDE Bigscreen
                UI is missing) loads App.qml (the pages, on org.kde.bigscreen.ui). Back, OK and the
                page stack are the library's (BackHandler, Button, ButtonDelegate, StackView); the
                look is the app's own. Add no Keys handler for Return, Enter, Select, Space, Escape
                or Back to them: the library already handles those, and a second handler acts twice.
tests/qml tests/qml-missing tests/qml-integration  the app's Qt Quick tests (scripts/test-ui.sh,
                scripts/test-ui-integration.sh); tests/fixtures/settings_service.py serves the
                real settings interface on a private bus for them and for scripts/ui-shots.sh
contrib/lights  the house's ambient-light script (outside the package and the coverage gate)
scripts/        capture-cec.sh (record cec-client output), smoke-tv.sh (inspect a live install),
                release-files.sh (the release job: install files, get.sh and SHA256SUMS)
install.sh uninstall.sh
get.sh          the one-line install: downloads the latest release's install files and wheel,
                checks them against its SHA256SUMS, and runs its install.sh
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
- [x] Make `plasma-bigscreen-inputhandler` let go of the CEC adapter. `install.sh` stops it and
      writes a systemd user drop-in that keeps it from starting (see "Bigscreen's input handler").
- [x] Create `~/.config/bigscreen-remote/lights.toml` from `contrib/lights/lights.example.toml`
      with the HyperHDR, LedFx and WLED addresses that `remote-lights.py` had hard-coded.
- [ ] `keyd` is installed but inactive, with a config for the same remote (`/etc/keyd/default.conf`).
      Leave it disabled or remove it.

In `Plasma-Bigscreen-Suite/bigscreen-bridge`:

- [ ] Add an optional adapter that forwards TV power, active source and volume to
      `org.bigscreen.Remote` on the session bus when that name is present. The bridge must keep
      working without it.
- [ ] Update `docs/phase-power-priority-plan.md`: it says Home Assistant owns CEC through its own
      integration. Home Assistant has no path to the bus; this daemon owns the adapter.

In `Plasma-Bigscreen-Suite/ha-bigscreen-bridge`:

- [ ] Expose TV power, active source and volume from the bridge's new adapter.
- [ ] Remove any reliance on a separate Home Assistant CEC integration for this TV.

On GitHub:

- [x] `shreyasajj/ci`'s `scripts/setup_repo.py shreyasajj/bigscreen-remote --apply`, run on
      2026-12-04: auto-merge, the ruleset, secret scanning and CodeQL default setup.
- [x] The `CI_APP_ID` and `CI_APP_PRIVATE_KEY` secrets, for Actions and Dependabot (set by the
      owner on 2026-12-04).

## Bigscreen's input handler

`plasma-bigscreen-inputhandler` opens the CEC adapter at startup whatever its settings say; its
`cecEnabled` property only stops it turning CEC keys into input, and nothing on its D-Bus
interface closes the adapter. The owner chose daemon-owned CEC, so `install.sh` stops the handler
and writes `~/.config/systemd/user/app-org.kde.plasma.bigscreen.inputhandler@.service.d/bigscreen-remote.conf`
with a `ConditionPathExists=!` on the install folder: Plasma still launches the unit at login and
systemd skips it. `uninstall.sh` removes the drop-in. The cost is Bigscreen's gamepad support.

## Open items

- The Remote Settings app (`ui/`) has only been rendered off-screen on the TV
  (`qml6 Main.qml -- --shot FILE --page lights|button:NAME[:ROW]|action:NAME[:SLOT]|overlay:NAME[:SLOT]|add`). Nobody has driven
  it with the remote yet: focus movement, the on-screen keyboard in the text pages, and what
  key the remote's Back button sends to Qt are unchecked. Since it uses KDE Bigscreen UI, OK acts
  when it is let go, a held OK or Back acts once, Back during the 140 ms page fade is ignored, and
  the mouse's Back button goes back: also unchecked with the real remotes.
- "Open an app" runs `gtk-launch <desktop id>`, and per-app bindings assume KWin reports that
  same ID for the app's windows. Neither is checked against a real app on the TV.

- The daemon's input reading on the TV: the TV does not answer Request Active Source while this
  PC is the source, so the reading often stays `unknown`, and one run went `self` then `other`
  for a reason not yet seen. Catch it with `bigscreen-remote run --verbose`, which logs every frame.
- `tests/fixtures/cec/tv-safe-session.txt` is a real queries-only session from the TV (a TV, this
  PC as Recorder 1 at 3.1.0.0, a "FireTV Sound+" audio system). A `scripts/capture-cec.sh full`
  session, with volume, standby and power on, is still to be recorded.
- The hardware checks: pass-through, volume, wake, input reclaim and the lights button passed on
  2026-12-04 (`docs/verification.md`, "Results on the TV"). Still to do: suspend and resume,
  `kill -9`, per-app bindings, a login with the
  input handler's drop-in in place, and a full `capture-cec.sh` session.
- After a logout and login on 2026-12-04 the service was not started again, so the remote was a
  plain keyboard until a reboot: `graphical-session.target` had failed to stop, so logging in
  started nothing it wants. The unit is now also wanted by `plasma-workspace.target`; a logout
  and login with that unit has not been tried.
- Suspend and resume, unplugging the receiver, the TV's own remote and a full CEC session worked for the owner on
  2026-12-04 (the full session was not saved as a fixture). The second spare button's key name
  is still unknown (it is not the Home button).
- LedFx did not answer on `localhost:8888` on the TV, so the lights cycle logs an error for it.

- The key name of the second spare button on the remote. `KEY_COMPOSE` is confirmed for one.
  Find the other with `bigscreen-remote keys` once the old root service is stopped.
