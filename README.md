# Couchloom Remote

> **Independent project:** Couchloom Remote is part of the [Couchloom](https://github.com/Plasma-Bigscreen-Suite), an unofficial, independent project for Linux television setups. It is not affiliated with or endorsed by KDE. Existing repository, release, package, command and service identifiers remain unchanged during the naming transition.

A small daemon for a TV PC running KDE Plasma Bigscreen (Plasma 6, Wayland) with a cheap USB air
remote, the kind whose receiver shows up as a keyboard. It runs as your own user and:

- **passes keys through**: Home, Back, OK, arrows and the air mouse behave exactly as before;
- **sends volume to the TV over HDMI-CEC** instead of changing the PC's volume;
- **makes any button programmable**: send keys, run a command, send a CEC command or call a D-Bus
  method, the same in every app, different per app, or depending on what is on screen, on tap or
  on hold;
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
- For the Remote Settings app only (the daemon needs none of these): `qml6`, Qt 6.11 or newer,
  Kirigami, KColorScheme and [KDE Bigscreen UI](https://invent.kde.org/libraries/bigscreen-ui)
  (`org.kde.bigscreen.ui`), at the commit the suite pins (`ef7d939`, version 0.1.0). Plasma
  Bigscreen already has Kirigami and KColorScheme. Bigscreen UI comes from the distribution's
  package where there is one, from a build installed with Qt, or from a private build in
  `~/.local/share/bigscreen-suite/bigscreen-ui`, which the app's tile finds by itself.
  `bigscreen-suite doctor` says which is missing and how to get it. Without it the app opens on a
  page that says so, and `install.sh` warns; the remote keeps working either way.

## Install

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases/latest/download/get.sh | sh
```

That downloads the latest release's install files and wheel, checks both against the release's
`SHA256SUMS` (nothing is unpacked or run if they do not match), and runs its `install.sh`.
`BIGSCREEN_REMOTE_VERSION=v1.2.3` before `sh` installs that release instead; options for
`install.sh` go after `sh -s --`. From a checkout, run `./install.sh` yourself instead.

Either way, this creates a virtual environment in `~/.local/share/bigscreen-remote`, writes a default config
if you have none, installs and starts the `bigscreen-remote` user service, and stops Bigscreen's
input handler and keeps it from starting, so the CEC adapter is free (Bigscreen loses its gamepad
support until you uninstall). Run it again to upgrade; your config is never
overwritten. `sh ~/.local/share/bigscreen-remote/uninstall.sh` (or `./uninstall.sh` from a
checkout) removes everything but the config. If stopping an installed service or timer fails,
the uninstaller keeps the installed files and reports the failed unit. Correct the user-service
error and run the same uninstall command again.

Once installed, it keeps itself up to date: a timer looks for a newer release once a day (at
night, or when the computer is next on) and installs it the same way. It waits while the Remote
Settings app is open. `bigscreen-remote update` does it now; `--no-auto-update` to `install.sh`,
or `systemctl --user disable --now bigscreen-remote-update.timer`, turns it off.

`BIGSCREEN_REMOTE_VERSION=v1.2.3` before `sh` installs that release. Options for `install.sh` go
after `sh -s --`, as in `... | sh -s -- --no-start`.

### Upgrade notes

- **`inherit` in a `when` entry, which the overlay actions in Remote Settings write, needs a
  release newer than 0.6.5** (an older daemon rejects the file as described below). Going back
  means taking the overlay actions off in the app first, or the entry out of the file.
- **`press` and `release` need a release newer than 0.5.0** (see the note below for how an older
  daemon treats a file that uses something it does not know). Going back means taking them out.
- **`dbus` actions, `[state.NAME]` tables and `when` lists need a release newer than 0.4.1.**
  A config file is checked strictly, so an older daemon rejects a file that
  uses any of them: at start it does not run, and on a reload it keeps the config it had and logs
  the problems. Upgrade first, then edit the config. A config written for an older release reads
  and behaves exactly as before; nothing has to be changed in it. Going back to an older release
  means taking those three things out of the file first.
- The repository moved from `shreyasajj/bigscreen-remote` to
  `Plasma-Bigscreen-Suite/bigscreen-remote`. An install made from the old address keeps updating:
  GitHub redirects the old address, and the first update brings the new one with it. Nothing has
  to be done by hand.

```sh
journalctl --user -u bigscreen-remote -f      # follow the log
systemctl --user restart bigscreen-remote
```

## Remote Settings, the app on the TV

`install.sh` adds a **Remote Settings** tile to the Bigscreen home screen. It is driven with the
remote: arrows, OK and Back.

- **Buttons.** Each button has a "press" and a "hold" action, the same in every app or different
  per app. Pick an action from the ready-made list (open an app, media keys, lights, TV off,
  suspend, the assistant, overlays, the screensaver ...) or type your own command, keys or CEC
  command.
- **With a camera or notification on screen.** On a button's page, under "While a camera or
  notification is on screen", choose **Dismiss the overlay** or **Expand the overlay** for its
  Press, Press twice or Hold (see "Overlay actions", below).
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
it was as `config.toml.bak`. Wake and sleep settings are only in the file. So are `[state.NAME]`
tables and a button's `when` list ("A button that depends on what is on screen", below): the app
says how many such actions a button has, keeps them exactly as they are on every save, and does
not edit them. The one exception is the entry the app writes itself for the overlay actions.
Removing or resetting a button in the app removes its `when` list with it.

### Overlay actions

When Home Assistant has Glance show the doorbell camera (or any other small overlay in a corner),
a button you choose can close it or make it full screen. In Remote Settings: the button → "While a
camera or notification is on screen" → **Press**, **Press twice** or **Hold** → **Dismiss the
overlay** or **Expand the overlay**. **As normal** takes it off again.

- They apply only while Glance shows a small overlay that takes no keys (Glance's `State` is
  `passive`). At any other time, and while Glance is not running, the button does exactly what it
  did before: the press, press twice and hold set above, or the key as normal.
- While an overlay is on screen, only the gesture chosen changes; the button's other gestures stay
  what they are. Give the lights button "Press twice: Dismiss the overlay" and, with the camera
  up, one press still changes the lights mode (after the 0.3 s wait for a second press), a hold
  still turns them off, and two presses close the camera and do nothing else.
- Each press does one thing: Glance's `dismiss` or `expand` of the overlay on screen, once, or the
  button's own action, never both.
- The arrows, OK and Back keep their plain press: on those only **Hold** can be given an overlay
  action. A small overlay takes no keys, so a plain Back goes to the app underneath, as before.
- "Expand" only works on an overlay that can be expanded; Glance refuses it otherwise, and the
  refusal is in the log.

The app writes one `when` entry on the button, after any written by hand, and a `[state.glance]`
table when there is none:

```toml
[buttons.lights]
key = "KEY_COMPOSE"
global = { tap = { command = ["lights", "cycle"] }, hold = { command = ["lights", "off"] } }
when = [
    { state = "glance", equals = "passive", inherit = true, double = { dbus = { service = "org.bigscreen.Glance", path = "/org/bigscreen/Glance", interface = "org.bigscreen.Glance", method = "Execute", args = ['{"id": "{id}", "command": "dismiss"}'] } } },
]
```

It refuses, and says why, when `[state.glance]` in the file reads another property, and when the
button already has an entry written by hand for a passive overlay (change that one in the file).
On Back it goes after the entries of "Back closes the assistant" (see "Back", below).

A `when` entry is either an action (`tap`, `hold`, `double`, `inherit` ...) or `normal = true`,
never both: `normal = true` with any of `tap`, `hold`, `double`, `repeat`, `press`, `release` or
`inherit` is rejected with that message. Both kinds can be on one button, the first that holds
wins.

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
| `timing.double_ms` | `300` | A second short press within this long makes a double tap (`double`) |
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

A button has `global`, or `apps` and `default`, never both: such a file is rejected. Either can
be combined with a `when` list, which is tried first (see below).

Where nothing is set, the key does what it normally does: it is passed on, or, for a volume key,
it changes the volume. That is so in an app with no entry when the button has no `default`, and
for the short press of a button that only has `hold`. A volume key can be a button like any other.

| Action | Example | Does |
| --- | --- | --- |
| keys | `{ keys = ["KEY_LEFTCTRL", "KEY_F"] }` | Presses the keys together |
| command | `{ command = ["systemctl", "suspend"] }` | Runs a program, no shell; killed after `timeout_s` (default 10) |
| cec | `{ cec = "mute" }` | `on`, `standby`, `as` (switch the TV to the PC), `volup`, `voldown`, `mute` |
| cec, raw | `{ cec = "tx 15:44:41" }` | Sends one CEC frame |
| dbus | `{ dbus = { service = "org.example.App", path = "/org/example/App", interface = "org.example.App", method = "Show", args = ["text", 3] } }` | Calls one method on the session bus and does not wait for it |
| nothing | `{ nothing = true }` | Takes the button and does nothing |

`tap` and `hold` each take one action or a list of them. With only `tap`, the action runs the
moment the button goes down; add `repeat = true` to repeat it while held. With `hold`, `tap` runs
on release if the button was let go before `hold_ms`.

A button with a `hold` can have two more:

| Slot | Runs |
| --- | --- |
| `press` | the moment the button goes down, before anyone knows whether it is a tap or a hold |
| `tap` | on release, if it was let go before `hold_ms` |
| `hold` | once, when it has been down for `hold_ms` |
| `release` | when it is let go after `hold` ran; never after a tap |

So a short press runs `press` then `tap`, and a long one `press`, `hold` and `release`, in that
order. Auto-repeat from the remote while it is held runs nothing more. Two buttons held at once
each keep their own order. If the daemon lets go of everything (a new config, or it stops) while a
hold is running, `release` runs then, once. `press` or `release` without `hold` is refused.

**Pressing twice.** `double` runs at the second of two short presses of the same button within
`timing.double_ms` (300 ms), and it runs alone: the single press does not also happen, and the
second press runs no `press`, `tap` or `hold`. A button that has a `double` waits `double_ms`
after a short press before it does what a single press does (its `tap`, or the key as normal when
it has none); pressing another button meanwhile ends the wait at once. Buttons without `double`
wait for nothing. `repeat` cannot be combined with it, and the settings app does not offer it on
the buttons that move around the screen (arrows, OK, Back), whose single press must stay instant.

```toml
# One press talks to the assistant, two open Glance's quick menu.
[buttons.voicecommand.global]
tap = { dbus = { service = "org.bigscreen.Assist", path = "/org/bigscreen/Assist", interface = "org.bigscreen.Assist", method = "Execute", args = ['{"id": "{id}", "command": "toggle", "source": "remote"}'] } }
double = { dbus = { service = "org.bigscreen.Glance", path = "/org/bigscreen/Glance", interface = "org.bigscreen.Glance", method = "Execute", args = ['{"id": "{id}", "command": "open", "experience": "tv-controls"}'] } }
```

In Remote Settings: Buttons → the button → **Press twice** → Overlays → **Open Glance quick
menu**. The call goes to Glance's own `Execute` on the session bus; D-Bus starts Glance for it
when Glance is not running.

A `dbus` call in `release` is quiet: it does not start a service that is not running, and a
failure is an ordinary line in the log, not a warning. Letting go of the button should not wake
anything up, and "nothing was listening" is not a problem there.

### D-Bus actions

A `dbus` action calls one method of another program on the **session bus**. `service`, `path`,
`interface` and `method` are required and are checked against the D-Bus rules for such names when
the file is read; `args` is optional.

| In `args` | Sent as |
| --- | --- |
| text, `"..."` | `s` (string) |
| a whole number from -2147483648 to 2147483647 | `i` (32-bit integer) |
| a whole number beyond that, within 64 bits | `x` (64-bit integer) |
| a number with a decimal point, `0.5` | `d` (double); `inf` and `nan` are refused |
| `true`, `false` | `b` (boolean) |

Nothing else can be sent: no lists, no tables, no other integer widths. A method that needs
those cannot be called this way.

The call is made and forgotten: the daemon does not wait for it, a button is never held up by it,
and its answer is not used. An answer that is an error, no answer within 5 seconds, a service that
is not running, and a session bus that is not there are each one line in the log and nothing more;
the call is not tried again. If D-Bus knows how to start the service, the call starts it, as any
D-Bus call does.

In a text argument, `{id}` is replaced with a new random identifier (a UUID) at every press, the
same one in every argument of that action. It exists because the components of the Plasma
Bigscreen Suite want a unique `id` in each request. It is the only thing ever filled in: nothing
from the key, the app, the environment or any state can be put into a call, and there is no way
to write a literal `{id}`.

The ready-made actions for the assistant (Assist), overlays (Glance) and the screensaver (Ambient)
are such calls, for example:

```toml
tap = { dbus = { service = "org.bigscreen.Glance", path = "/org/bigscreen/Glance", interface = "org.bigscreen.Glance", method = "Execute", args = ['{"id": "{id}", "command": "expand"}'] } }
```

They are offered in the Remote Settings app and do nothing until one is given to a button.

### The assistant's button

Plasma Assist takes a press to start listening or to stop, and a hold as push-to-talk: it hears
you for as long as the button is down and answers when you let go. Its four ready-made actions,
given to one button (here the voice button, in Remote Settings under the button's "Press", "Hold",
"As it goes down" and "Let go after a hold"):

```toml
[buttons.voice]
key = "KEY_VOICECOMMAND"

[buttons.voice.global]
press = { dbus = { service = "org.bigscreen.Assist", path = "/org/bigscreen/Assist", interface = "org.bigscreen.Assist", method = "Execute", args = ['{"id": "{id}", "command": "prepare"}'] } }
tap = { dbus = { service = "org.bigscreen.Assist", path = "/org/bigscreen/Assist", interface = "org.bigscreen.Assist", method = "Execute", args = ['{"id": "{id}", "command": "toggle", "source": "remote"}'] } }
hold = { dbus = { service = "org.bigscreen.Assist", path = "/org/bigscreen/Assist", interface = "org.bigscreen.Assist", method = "Execute", args = ['{"id": "{id}", "command": "activate", "source": "remote", "mode": "hold"}'] } }
release = { dbus = { service = "org.bigscreen.Assist", path = "/org/bigscreen/Assist", interface = "org.bigscreen.Assist", method = "Execute", args = ['{"id": "{id}", "command": "finish"}'] } }
```

- `press`, the moment the button goes down: `prepare`. Assist opens the microphone and keeps
  the last 3 seconds in memory, on the TV only, so that what you say before `hold_ms` is up is
  not lost. Nothing is sent anywhere unless a turn starts; it is dropped after 3 seconds.
- `tap`: `toggle`. Starts listening when idle, otherwise stops the turn, whatever it is doing.
- `hold`: `activate` with `"mode": "hold"`. Listens, with what was kept since the button went
  down, and only stops when the button is let go (or after Assist's longest hold, 30 seconds by
  default).
- `release`: `finish`. Sends what was heard to Home Assistant and answers. A hold shorter than
  0.3 seconds in Assist's own reckoning is cancelled and nothing is sent.

Why `hold_ms` can stay at 600: the hold is recognised only after `hold_ms`, and `prepare` is
what keeps the first word, so a quick press still toggles and a long one still hears everything
said from the moment the button went down. With Assist not running, the press, tap and hold each
write a line to the log and `release` stays silent.
 With
the component not installed, the press only writes a line to the log. A component that is
installed but stopped is started by the press when it ships a D-Bus service file, as the suite's
components do.

### A button that depends on what is on screen

A `[state.NAME]` table names a D-Bus property on the session bus, and a button's `when` list
says what the button does while that property has a given value:

```toml
[state.glance]
service = "org.bigscreen.Glance"
path = "/org/bigscreen/Glance"
interface = "org.bigscreen.Glance"
property = "State"

[buttons.info]
key = "KEY_INFO"
when = [
    { state = "glance", equals = "passive", tap = { dbus = { service = "org.bigscreen.Glance", path = "/org/bigscreen/Glance", interface = "org.bigscreen.Glance", method = "Execute", args = ['{"id": "{id}", "command": "expand"}'] } } },
    { state = "glance", equals = "fullscreen", tap = { dbus = { service = "org.bigscreen.Glance", path = "/org/bigscreen/Glance", interface = "org.bigscreen.Glance", method = "Execute", args = ['{"id": "{id}", "command": "minimize"}'] } } },
]
```

With a small overlay on screen this button makes it full screen; with a full-screen one it makes
it small again; at any other time the key does what it did before. This is an example, not a
default: it is in `config/config.example.toml` as comments.

- Each entry has `state` (the NAME of a `[state.NAME]` table; a name with no table is a mistake
  and the file is rejected), then either `equals = "value"` or `in = ["value", "other"]`, then
  `tap`, `hold`, `double` and `repeat` exactly as in any other binding. Inline tables stay on one
  line each.
- Without `inherit`, an entry that holds is the button's whole binding: what it does not set, the
  button does not do. With `inherit = true`, the `tap`, `hold` and `double` it sets replace those
  of the button, and the rest is what the button does without the list (a `hold` it sets comes
  with its own `press` and `release`; a `tap` that repeats keeps repeating only with nothing
  added beside it).
- The list is tried **before** `global`, `apps` and `default`, in the order written, and the first
  entry that holds wins. When none holds, the button does what it does without the list:
  `global`, or the focused app's entry in `apps`, or `default`. `when` goes with either kind of
  button (the rule that `global` excludes `apps` and `default` is unchanged), and a button may
  have `when` alone: then, when no entry holds, the key does what it normally does.
- An entry does not hold while the service is not running, while the property cannot be read,
  before its first value has arrived, when the session bus is missing, and when the value is
  something else. So a button keeps its usual behaviour when a component is not installed or
  shows nothing.
- The daemon keeps the values up to date from the service's `PropertiesChanged` signals; nothing
  is asked on the bus when a button is pressed. What a press does is decided when the button goes
  down and stays decided until it is let go, whatever changes meanwhile, as with per-app bindings.
- Values are compared as text, exactly: a text property as it is, a boolean as `true` or `false`,
  a whole number in decimal digits. A property of any other type matches nothing.
- Reading a state never starts its service.

The wake rule comes first: a press that wakes the TV or brings it back to the PC is swallowed
before any binding, `when` included.

An entry may say `normal = true` instead of an action: while it holds, the key does what it
normally does (it is passed on, pressed and released as on the remote), and the entries after it
are not tried. `normal = true` takes no `tap`, `hold` or `repeat`.

Besides the `[state.NAME]` tables there is one state built in, with no table: `previous_app`,
`true` while the Bigscreen home screen is in front and the application that was in front before
it is still open, otherwise `false` (see "Back"). A `[state.previous_app]` table written in the
file comes first, so a file that used that name before keeps its meaning.

### Back

Back does one thing per press, and the first row that applies wins:

| | When | Back |
| --- | --- | --- |
| 1 | A Glance card or menu has the keyboard (Glance's `State` is `interactive` or `fullscreen`) | The key as normal: Glance closes its own card or menu, and nothing else happens |
| 2 | The assistant is on screen (Assist's `Presented` is `true`) | Assist's `back` command (it makes the answer small, or puts the assistant away); the key is not passed on |
| 3 | The home screen is in front, opened over an app that is still open | That app comes back; the key is not passed on |
| 4 | Otherwise | The key as normal (on the home screen alone: its own Back, the home menu) |

So closing a card never also dismisses the assistant or reaches the app underneath, and Back on
the assistant never reaches the app either. In Remote Settings it is one switch: **Back closes the
assistant**, at the end of the button list. It writes exactly this into `config.toml`:

```toml
[state.glance]
service = "org.bigscreen.Glance"
path = "/org/bigscreen/Glance"
interface = "org.bigscreen.Glance"
property = "State"

[state.assist_presented]
service = "org.bigscreen.Assist"
path = "/org/bigscreen/Assist"
interface = "org.bigscreen.Assist"
property = "Presented"

[buttons.back]
key = "KEY_BACK"
when = [
    { state = "glance", in = ["interactive", "fullscreen"], normal = true },
    { state = "assist_presented", equals = "true", tap = { dbus = { service = "org.bigscreen.Assist", path = "/org/bigscreen/Assist", interface = "org.bigscreen.Assist", method = "Execute", args = ['{"id": "{id}", "command": "back"}'] } } },
    { state = "previous_app", equals = "true", tap = { focus = "previous" } },
]
```

- The three entries go at the front of Back's `when` list, before any written by hand, which keep
  their order; a Back button that already exists keeps its name and its hold. Switching it off
  removes exactly these entries, and the two state tables unless another button tests them.
- The switch refuses, and says why, rather than guess: when `[state.glance]` or
  `[state.assist_presented]` in the file is some other property, when Back already has its own
  entry for one of these states, or when the entries were changed by hand. The entry of the
  overlay actions is not such an entry: Back with Hold → "Dismiss the overlay" and this switch go
  together, in either order. The three rows come first, so with the assistant on screen, or on
  the home screen with an app to go back to, a press of Back (held or not) does that row's one
  thing; with only a small overlay on screen, holding Back dismisses it and a short Back is Back.
  Switching the routing off keeps the overlay action and `[state.glance]`.
- A missing Glance or Assist, or one too old to have `Presented`, is a state that is not known:
  the row does not apply and Back is as before. Reading a state never starts its service; Assist's
  `back` command can (D-Bus activation), as any `dbus` action can.
- Row 3 needs the KWin script (it reports which window is in front): the home screen is Plasma's
  desktop window, and an app is a window the home screen's task list shows, never an overlay. The
  remote remembers, in memory only, the last app that was in front, and forgets it when that
  window closes, when the session is locked, when KWin restarts and when the daemon restarts.
  `{ focus = "previous" }` has KWin bring that window back (also "Go back to the previous app" in
  the ready-made list). Without KWin's reports `previous_app` is never `true`.
- What a press does is decided as Back goes down. A Back passed on as the key is released exactly
  once, also when a card opens or closes while it is held.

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
| `ReportActiveWindow(s windowId, s kind)`, `ReportWindowClosed(s windowId)` | method | Used by the daemon's own KWin script: KWin's ID of the window in front and whether it is the home screen (`launcher`), an app (`app`) or something else |
| `PreviousWindow() → s` | method | Used by the daemon's own KWin script for `{ focus = "previous" }`: the window to bring back, or empty |
| `TvPower` | property | `on`, `standby` or `unknown` |
| `ActiveSource` | property | `self`, `other` or `unknown` |
| `CecConnected` | property | Whether the adapter is open |
| `ActiveApp` | property | App ID of the focused window, or empty |
| `VolumeTarget` | property | Where volume steps go: `tv`, `audio` or `auto` (`cec.volume_target`) |

Interface `org.bigscreen.Remote.Navigation`, on the same object, for a phone remote such as
Couchloom Cast's:

| Member | Kind | |
| --- | --- | --- |
| `Press(s key)` | method | Presses and releases one key on the action keyboard, as the TV's own remote's buttons arrive over CEC: `up`, `down`, `left`, `right`, `ok` (Enter), `back` (Back), `home` (Home page). Any other value is refused with `org.bigscreen.Remote.Error.InvalidKey` |
| `Keys` | property | The keys `Press` accepts |

It types no text, sends no CEC and takes no key code: a caller can only choose one of the seven
names. The key goes to the window in front without the remote's button bindings or Back routing,
like the TV's own remote's arrows.

```sh
busctl --user call org.bigscreen.Remote /org/bigscreen/Remote org.bigscreen.Remote VolumeUp
busctl --user get-property org.bigscreen.Remote /org/bigscreen/Remote org.bigscreen.Remote TvPower
busctl --user call org.bigscreen.Remote /org/bigscreen/Remote org.bigscreen.Remote.Navigation Press s ok
```

## Security

- Everything here runs as your own user, and the session bus is trusted as that user.
- The config file belongs to you, and what is in it is carried out with your rights: a `command`
  action runs any program you could run, and a `dbus` action can call any method on the session
  bus that you could call yourself, with fixed arguments written in the file. Neither gives a
  button more rights than you have. Whoever can write `~/.config/bigscreen-remote/config.toml`
  can do both, so keep the file writable by you alone.
- State conditions only read: the daemon calls `Get` on the properties named in `[state.NAME]`
  tables and listens for their changes. It never sets a property and never starts a service to
  read one. A program on the session bus that owns a name used in a `[state.NAME]` table decides
  which of that button's `when` entries applies; it cannot make the button do anything that is
  not written in the config.
- Any program on the session bus can already call `org.bigscreen.Remote.Settings.Apply`, which
  changes the buttons, and so set a button to a command or a D-Bus call. That was so before
  `dbus` actions existed and they do not widen it: the session bus is not a boundary between
  programs of the same user. Programs kept off the session bus (a sandbox with no bus access)
  cannot.
- D-Bus calls and state reads use the session bus only, never the system bus.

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

### Settings app checks

`sh scripts/test-ui.sh` runs the settings app's Qt Quick tests offscreen, with a private home,
private XDG directories and a private session bus; it opens no input device and does not talk to
the installed daemon. It needs `qmltestrunner`, Qt Quick Test, Qt Quick Controls and KDE Bigscreen
UI (installed with Qt, or on `QML_IMPORT_PATH`, which it passes on):

- `tests/qml`: the list rows (focus, arrows, Return, Enter, Select and Space each choose once and
  on release, disabled rows, clicks, accessible names), the pages and Back (Back and Escape leave
  one page, quit on the first, are ignored during the page change; the mouse's Back button), and
  the text page (typing, Save, Back).
- `tests/qml-missing`: the window with Bigscreen UI hidden by `tests/fixtures/qml-shadow`: the
  message page, and that OK and Back close it.
- the self-test: `qml6 ui/Main.qml -- --self-test` exits 0 when the pages load and 1 when not.

`sh scripts/test-ui-integration.sh` drives the app with keys and the mouse through the real
`Backend.qml` and D-Bus to the real settings service (`tests/fixtures/settings_service.py`) on a
copy of the example config, then checks that the changes are in the file and the rest of it is
kept. Then it opens the app as the tile does (`bigscreen-remote settings`) with Bigscreen UI
hidden: it must show its message, and open its pages once the suite's private build is there. It also
needs `org.kde.plasma.workspace.dbus` and a Python with `dbus-next` and this package (`PYTHON`).

`sh scripts/ui-shots.sh OUT [WIDTHxHEIGHT] [UI_DIR]` draws every page `--page` reaches against the
same service, to compare one checkout's pages with another's.

CI runs the first two in the `ui` job, in a Fedora container where `scripts/ci-ui-setup.sh`
builds Bigscreen UI at the pinned commit.

## License

MIT, see [LICENSE](LICENSE).
