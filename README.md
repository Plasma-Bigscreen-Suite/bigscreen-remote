# Bigscreen Remote

A small daemon for a TV PC running KDE Plasma Bigscreen (Plasma 6, Wayland) with a cheap USB air
remote, the kind whose receiver shows up as a keyboard. It runs as your own user and:

- **passes keys through**: Home, Back, OK, arrows and the air mouse behave exactly as before;
- **sends volume to the TV over HDMI-CEC** instead of changing the PC's volume;
- **makes any button programmable**: send keys, run a command or send a CEC command, the same in
  every app or different per app, on tap or on hold;
- **wakes the TV**: with the TV off, any press turns it on and switches it to the PC; with the TV
  on another input, a press switches it back. That press is not passed on;
- **owns the CEC adapter** and offers it to other local software over D-Bus.

If the daemon stops, or CEC, KWin or D-Bus are unavailable, the remote keeps working as a plain
keyboard.

## Requirements

- Linux with Python 3.12 or newer, systemd, and a Wayland or X11 desktop (per-app bindings need
  KWin 6).
- A USB CEC adapter and `cec-client` (package `cec-utils`), for volume and wake.
- Your user in the `input` group and able to write `/dev/uinput`. `install.sh` checks both and
  prints the fix. Nothing runs as root.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/Plasma-Bigscreen-Suite/bigscreen-remote/main/get.sh | sh
```

That downloads the latest release and runs its `install.sh`. From a checkout, run `./install.sh`
yourself instead.

Either way, this creates a virtual environment in `~/.local/share/bigscreen-remote`, writes a default config
if you have none, installs and starts the `bigscreen-remote` user service, and stops Bigscreen's
input handler and keeps it from starting, so the CEC adapter is free (Bigscreen loses its gamepad
support until you uninstall). Run it again to upgrade; your config is never
overwritten. `./uninstall.sh`, from a checkout, removes everything but the config.

Once installed, it keeps itself up to date: a timer looks for a newer release once a day (at
night, or when the computer is next on) and installs it the same way. It waits while the Remote
Settings app is open. `bigscreen-remote update` does it now; `--no-auto-update` to `install.sh`,
or `systemctl --user disable --now bigscreen-remote-update.timer`, turns it off.

`BIGSCREEN_REMOTE_VERSION=v1.2.3` before `sh` installs that release. Options for `install.sh` go
after `sh -s --`, as in `... | sh -s -- --no-start`.

```sh
journalctl --user -u bigscreen-remote -f      # follow the log
systemctl --user restart bigscreen-remote
```

## Remote Settings, the app on the TV

`install.sh` adds a **Remote Settings** tile to the Bigscreen home screen. It is driven with the
remote: arrows, OK and Back.

- **Buttons.** Each button has a "press" and a "hold" action, the same in every app or different
  per app. Pick an action from the ready-made list (open an app, media keys, lights, TV off,
  suspend ...) or type your own command, keys or CEC command.
- **Add a button.** Choose it, then press the button on the remote. Every button counts on that
  screen, Back too; to cancel, wait for the countdown.
- **Timing.** How long a hold is, and how long the volume waits before it repeats and how often.
- **Lights.** The HyperHDR, LedFx and WLED addresses the `lights` command uses.
- **About.** The version, whether a newer release is out, and the line that installs it.

The plain press of the arrows, OK and Back cannot be changed there, so the app always stays
usable; their hold action can. The volume buttons are buttons like any other: they change the
volume wherever nothing else is set for them.

Only one copy of the app is ever open: pressing its tile again brings back the one that is open.

The first save rewrites `config.toml` without the comments typed into it and keeps the file as
it was as `config.toml.bak`. Wake and sleep settings are only in the file.

Add your own ready-made actions in `~/.config/bigscreen-remote/presets.toml`:

```toml
[[preset]]
id = "kodi-movies"
name = "Kodi: movies"
group = "Apps"
action = { command = ["kodi-send", "--action=ActivateWindow(videos,movies)"] }
```

`ask = "app"`, `"key"` or `"text"` makes the app ask for one and puts it where the action says
`{app}`, `{key}` or `{text}`. The shipped list is `src/bigscreen_remote/data/presets.toml`.

## Configuration

`~/.config/bigscreen-remote/config.toml`. Every setting is optional. Changes are picked up within
two seconds, with no restart; a file with mistakes is rejected as a whole, the running config is
kept, and the log lists every problem. Check a file by hand with:

```sh
bigscreen-remote check-config
```

| Setting | Default | Meaning |
| --- | --- | --- |
| `device.vendor`, `device.product` | `0x1915`, `0x1025` | USB ID of the remote's receiver (`lsusb`) |
| `timing.hold_ms` | `600` | A button held this long runs its `hold` action |
| `timing.ramp_delay_ms` | `400` | Volume held: wait before repeating |
| `timing.ramp_period_ms` | `300` | Volume held: time between steps |
| `cec.client` | `"cec-client"` | Program or full path |
| `cec.osd_name` | `"Bigscreen"` | Name the TV shows for the PC, at most 14 characters |
| `cec.volume_target` | `"auto"` | `"tv"`, `"audio"` (soundbar or receiver), or `"auto"`: the TV first, the audio system if the TV refuses |
| `cec.poll_s` | `30` | How often the TV is asked for its power state |
| `cec.navigation.enabled` | `true` | Turn the TV's own remote (over CEC) into key presses |
| `cec.navigation.keys` | arrows, Enter, Back, Home | CEC button → key: `up`, `down`, `left`, `right`, `select`, `exit`, `root_menu` |
| `volume.up`, `.down`, `.mute` | `KEY_VOLUMEUP`, `KEY_VOLUMEDOWN`, `KEY_MUTE` | Keys that go to CEC and never reach the PC |
| `wake.enabled` | `true` | Wake the TV, or reclaim its input, on a press |
| `wake.timeout_s` | `15` | Stop waiting for the TV to come on after this long |
| `wake.reassert_s` | `[2, 6]` | Claim the input again this long after waking |
| `sleep.standby_tv_on_suspend` | `true` | Put the TV in standby when the PC suspends |
| `sleep.resume_commands` | `[]` | Commands to run after resume, once the TV is back on |
| `sleep.resume_delay_s` | `5` | Wait this long for the TV before running them |
| `sleep.reclaim_gaps_s` | `[2, 4, 8, 16, 32, 64]` | Claim the input again at these gaps after resume |

See [config/config.example.toml](config/config.example.toml) for a commented file.

### Programmable buttons

Find out what a button sends (stop the service first, it holds the remote):

```sh
systemctl --user stop bigscreen-remote
bigscreen-remote keys
```

A button that prints nothing only sends infrared to the TV and cannot be bound.

Bind a button **globally**, the same in every app:

```toml
[buttons.lights]
key = "KEY_COMPOSE"
global = { tap = { command = ["lights", "cycle"] }, hold = { command = ["lights", "off"] } }
```

or **per app**, by the focused window's app ID (its desktop file name), with an optional binding
for every other app:

```toml
[buttons.star]
key = "KEY_F5"
default = { tap = { keys = ["KEY_LEFTMETA"] } }

[buttons.star.apps."org.kde.dolphin"]
tap = { keys = ["KEY_LEFTCTRL", "KEY_F"] }

[buttons.star.apps."com.stremio.tv"]
tap = { cec = "tx 15:44:41" }
```

A button has `global`, or `apps` and `default`, never both: such a file is rejected.

Where nothing is set, the key does what it normally does: it is passed on, or, for a volume key,
it changes the volume. That is so in an app with no entry when the button has no `default`, and
for the short press of a button that only has `hold`. A volume key can be a button like any other.

| Action | Example | Does |
| --- | --- | --- |
| keys | `{ keys = ["KEY_LEFTCTRL", "KEY_F"] }` | Presses the keys together |
| command | `{ command = ["systemctl", "suspend"] }` | Runs a program, no shell; killed after `timeout_s` (default 10) |
| cec | `{ cec = "mute" }` | `on`, `standby`, `as` (switch the TV to the PC), `volup`, `voldown`, `mute` |
| cec, raw | `{ cec = "tx 15:44:41" }` | Sends one CEC frame |

`tap` and `hold` each take one action or a list of them. With only `tap`, the action runs the
moment the button goes down; add `repeat = true` to repeat it while held. With `hold`, `tap` runs
on release if the button was let go before `hold_ms`.

### Wake

A press is swallowed only when the TV is known to be in standby or known to be on another input,
and while the TV is still coming on. If the daemon cannot tell (CEC down, TV not answering), the
press goes through as usual.

## D-Bus

Session bus, name `org.bigscreen.Remote`, object `/org/bigscreen/Remote`, interface
`org.bigscreen.Remote`.

| Member | Kind | |
| --- | --- | --- |
| `PowerOn()`, `Standby()`, `MakeActiveSource()` | method | |
| `VolumeUp()`, `VolumeDown()`, `Mute()` | method | Use the configured volume target |
| `SendCec(s frame)` | method | One raw frame, such as `1f:82:10:00` |
| `Reload()` → `s` | method | Reload the config; returns the problems found, or an empty string |
| `ReportActiveApp(s appId)` | method | Used by the daemon's own KWin script |
| `TvPower` | property | `on`, `standby` or `unknown` |
| `ActiveSource` | property | `self`, `other` or `unknown` |
| `CecConnected` | property | Whether the adapter is open |
| `ActiveApp` | property | App ID of the focused window, or empty |

```sh
busctl --user call org.bigscreen.Remote /org/bigscreen/Remote org.bigscreen.Remote VolumeUp
busctl --user get-property org.bigscreen.Remote /org/bigscreen/Remote org.bigscreen.Remote TvPower
```

## Troubleshooting

| Log line | Cause | Fix |
| --- | --- | --- |
| `Cannot grab /dev/input/event…` | Another program has the remote | Stop it; the daemon retries every 2 s |
| `Cannot create virtual input devices` | `/dev/uinput` is not writable | Install `udev/70-bigscreen-remote.rules` |
| `cec-client exited`, again and again | The CEC port is locked by another program | Run `install.sh` again (it stops Bigscreen's input handler); stop other CEC clients |
| `Cannot start cec-client` | Not installed | Install `cec-utils` |
| `Cannot load the KWin script` | No KWin 6 on the session bus | Per-app buttons use their `default` |
| `… is taken on the session bus` | The daemon is already running | `systemctl --user status bigscreen-remote` |

`scripts/smoke-tv.sh` prints the service state, who holds the adapter, and what the daemon knows
about the TV.

## Development

```sh
pip install -e ".[test]"
python -m pytest --cov --cov-report=term-missing   # 100% line coverage is required
ruff check . && ruff format --check .
```

Everything runs without hardware, on Linux and macOS: evdev, uinput, `cec-client` and D-Bus are
faked in the tests. See [AGENTS.md](AGENTS.md) for the rules and layout, and
[docs/superpowers/specs](docs/superpowers/specs) for the design.
