# Bigscreen Remote settings app: design

Date: 2026-12-04. Status: waiting for the owner's approval.

## Intent

The owner wants to change what the remote's buttons do from the couch, without SSH or a text
editor. Examples they gave: "make this button open Kodi", "make hold on OK do X in YouTube",
"make it switch lights". They also want to add buttons the daemon does not know yet, and to set
the addresses the lights script uses.

## Goals

- An app on the TV, opened from a tile on the Bigscreen home screen, readable from 3 metres and
  driven entirely with the air remote (arrows, OK, Back).
- Every button the daemon handles is listed. Each has a tap action and a hold action, set either
  for everywhere or per app.
- Actions are picked from a ready-made list. A "Custom" entry lets the owner type a command, a
  key combination or a CEC command.
- New buttons are added by pressing them: "Add a button", press it, name it.
- The ready-made list can grow without code changes.
- A Lights page sets the HyperHDR, LedFx and WLED addresses.
- A change takes effect as soon as it is saved, with no restart.

## Non-goals

- Editing from a phone or another computer. There is no web page and no network listener.
- Editing every config option. Timing, wake and sleep settings stay in the file.
- A mouse or touch layout. The air mouse will work, but nothing is designed for it.

## Anti-goals

- The owner must never be able to lock themselves out. If a saved change makes the remote
  unusable, the app has failed, whatever else it does.
- A saved change must never leave a config the daemon refuses to load.
- The app must not become required: the daemon runs the same with the app not installed.

## Constraints

- The project's rules stand: Python 3.12, runtime dependencies `evdev` and `dbus-next` only, no
  root, no network listener, 100% line coverage of `src/bigscreen_remote`, the daemon fails open.
- The TV has `qml6`, Kirigami, `org.kde.bigscreen` (Bigscreen's 10-foot controls) and
  `org.kde.plasma.workspace.dbus` (D-Bus from QML). It has PySide6 system-wide, but the daemon's
  virtual environment does not see it.
- Python 3.12 can read TOML but not write it.
- A button with a global binding cannot also have per-app bindings (existing rule).

## Approaches

1. **A QML app that talks to the daemon over D-Bus (chosen).** Plain QML files run by `qml6`,
   using Bigscreen's own controls so it looks and navigates like the rest of the TV. All rules,
   validation and file writing live in the daemon, where they are tested. No new dependency.
   Cost: the QML itself is outside the Python coverage gate, so it must stay thin.
2. **A Python Qt app (PySide6).** Easier to test in Python, but adds a large dependency that is
   only present by luck on this TV, and breaks the "add nothing else" rule.
3. **A web page served by the daemon.** Editable from a phone, but needs a network listener,
   which the rules forbid, and a browser on the TV is a poor 10-foot interface.

The owner picked 1.

## Design

### The app

`ui/` in the repository holds the QML. `install.sh` copies it to
`~/.local/share/bigscreen-remote/ui` and writes
`~/.local/share/applications/bigscreen-remote-settings.desktop` ("Remote Settings",
`Exec=qml6 .../Main.qml`), which makes the tile appear. `uninstall.sh` removes both.

Screens:

- **Buttons** (home). A grid of large tiles, one per button: its name, its key, and a one-line
  summary ("Tap: Lights, next mode. Hold: Lights off"). A last tile: "Add a button". A side
  entry leads to Lights.
- **Button.** Two rows, Tap and Hold, each showing the current action. A switch: "Same in every
  app" or "Different per app". In per-app mode there is a list of apps that have their own
  actions, an "Add an app" entry and "In every other app". Also: rename, remove.
- **Pick an action.** The ready-made list in groups, then "Custom". An entry that needs a
  detail opens a second step: an app picker, a key picker or a text field.
- **Add a button.** "Press the button you want to add." The daemon reports the next key
  pressed. If it is already listed, the app opens that button instead.
- **Lights.** Fields for the HyperHDR address, the LedFx address, the WLED hosts and the gap.

Text entry uses the on-screen keyboard Bigscreen already shows.

### The ready-made list

Presets are data, not code. The package ships `presets.toml`; the owner can add more in
`~/.config/bigscreen-remote/presets.toml`. A preset has a name, a group, an action (the same
tables the config uses: `keys`, `command`, `cec`) and at most one placeholder that the app asks
for: `{app}` (picked from installed apps), `{key}` (picked from key names) or `{text}`.

Shipped presets:

| Group | Presets |
|---|---|
| Apps | Open an app (pick one) |
| Media | Play/pause, Next, Previous, Stop, Fullscreen |
| Navigation | Home, Back, Menu, Send a key (pick one) |
| Lights | Next mode, Off |
| TV | Turn off, Switch to this PC, Mute |
| PC | Suspend |
| Other | Do nothing |

"Custom" is always last: a command line, a key combination, or a CEC command.

"Open an app" runs the app's own launch command from its `.desktop` file. The same list of
installed apps supplies the per-app choices, matched to the app ID KWin reports.

### What the daemon gains

New methods on `org.bigscreen.Remote`, all exchanging JSON strings:

- `GetButtons()`: every button with its bindings, each binding marked with the preset it
  matches, if any.
- `SetButton(json)`, `RemoveButton(name)`: validate, write the config, reload. They return an
  empty string or the error messages the config check produces.
- `ListPresets()`, `ListApps()`.
- `CaptureKey(timeout_s)`: the next key pressed on the remote is swallowed and returned by name
  instead of acting. Ends on timeout or when the caller leaves the bus.
- `GetLights()`, `SetLights(json)`: read and write `lights.toml`.

The daemon writes `config.toml` itself with a small TOML writer for exactly the shapes the
config uses. The new file is checked with the existing validation before it replaces the old
one, and the old one is kept as `config.toml.bak`. Comments in a hand-edited file are lost on
the first save from the app; the app says so once.

### Not locking yourself out

- The app will not change the tap action of the arrows, OK or Back. Their hold action can be
  set (that is the "hold OK in YouTube" case).
- Volume keys are shown but marked as handled by the TV; they cannot be rebound in the app.
- "Reset this button" and "Reset everything" restore the shipped defaults.
- The existing rule stays: any failure leaves the remote working as a plain keyboard.

## My calls (not the owner's)

- Presets as TOML data with one placeholder each.
- The daemon owns all file writing; the app never touches files.
- Navigation keys' tap actions are locked in the app. The volume keys were too; since 2026-12-04
  they are set up like any button, and a timing page changes `[timing]` (`set_timing`).
- Losing comments in `config.toml` on first save, with a backup file.
- `lights.toml` stays a separate file, edited through the daemon.
- Timing, wake and sleep settings are not in the app.

## Left to the builder

- QML layout details, within Bigscreen's controls and a minimum text size readable at 3 metres.
- How the QML is checked in CI (for example `qmllint` where available); the logic it relies on
  is all in the daemon and covered there.
- The exact JSON shapes.
