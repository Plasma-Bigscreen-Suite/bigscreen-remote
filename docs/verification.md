# Verification

## Done without hardware

- 100% line coverage of `src/bigscreen_remote` over the unit and component tests, on macOS
  (Python 3.14) and in CI on Linux (Python 3.12), with evdev, uinput, `cec-client`, KWin and
  logind faked.

## Done on the TV, changing nothing (2026-12-04)

Run over SSH in a throwaway folder, with the old scripts and Bigscreen's CEC left as they were.

| Check | Result |
| --- | --- |
| Package installs into a virtual environment on Python 3.12.3 | Pass |
| The whole test suite on the TV, with the real python-evdev installed | Pass |
| Listen-only device discovery with the real python-evdev | Picks `event3` (keyboard), `event4` (mouse), `event5` (consumer control), `event7` (system control); skips `event8` |
| `evdev.UInput.from_device` accepts the `name` argument the adapter passes | Yes |
| `cec-client` log line shape (`LEVEL:   [   ms]<tab>text`) | As assumed, seen on its error lines |
| Bigscreen's CEC switch | D-Bus property `cecEnabled` on `/InputHandler`; it does not free the adapter, so `install.sh` stops the handler instead |

## Still to do on the TV, with the owner present

None of these has been run. Each changes what the TV or the remote does.

1. Remove the old root scripts (commands in `AGENTS.md`), then `./install.sh`.
2. `journalctl --user -u bigscreen-remote`: four nodes in use, `CEC connected`, a TV power line.
3. `scripts/capture-cec.sh full > tests/fixtures/cec/tv-session.txt` with the service stopped;
   commit it and extend `test_every_transcript_line_parses_or_is_ignored`. Confirm from it:
   - traffic lines are `TRAFFIC: [ms]<tab><< frame` / `>> frame`;
   - `waiting for input` is printed once the adapter is open;
   - starting and stopping `cec-client` does not switch the TV on or off by itself;
   - the first non-poll outgoing frame carries this PC's logical address.
4. `bigscreen-remote keys` with the service stopped: note every button's key name, and bind the
   second spare button.
5. Pass-through: arrows, OK, Back, Home and the air mouse feel as before.
6. Volume up, down and mute change the TV or soundbar; `wpctl get-volume @DEFAULT_AUDIO_SINK@`
   does not change; holding ramps.
7. Wake: TV in standby, one press turns it on and switches to the PC without moving the selection.
   TV on another input: one press switches back.
8. Lights button: tap cycles, hold turns off. A per-app binding fires only in its app.
9. Suspend and resume: TV goes to standby, comes back on the PC's input, the remote works.
10. Unplug and replug the receiver: works again within a few seconds. `kill -9` the daemon: the
    remote works as a plain keyboard until systemd restarts it.
11. `busctl --user call org.bigscreen.Remote /org/bigscreen/Remote org.bigscreen.Remote VolumeUp`
    changes the volume.
12. The TV's own remote still navigates Bigscreen (now through the daemon).

## Results on the TV, 2026-12-04

Checked by the owner with the remote in hand, the service running, and the log followed over SSH.

| Step | Result |
|---|---|
| 3 | A queries-only session is recorded (`tests/fixtures/cec/tv-safe-session.txt`) and confirms the four points. The full session is not recorded. |
| 5 | Pass: the keys feel the same. The air mouse was not asked about. |
| 6 | Pass for volume changing on the TV side. PC volume staying put, and ramping on hold, were not checked separately. |
| 7 | Pass, both cases. The log shows `TV is in standby: turning it on`, power on about 5 s later, and `input other` back to `input self` within a second. |
| 8 | Pass for tap and hold. LedFx did not answer on `localhost:8888`, so its step in the cycle only logged an error. Per-app bindings are not checked. |
| 4, 9, 10, 11, 12 | Not done. For 11 the call returned without error; nobody watched the volume. |

## D-Bus actions and state conditions: still to do on the TV, with the owner present

Added with the `dbus` action, `[state.NAME]` and `when`. The automated tests run the daemon
against a stand-in session bus; none of the steps below has been run on a television, and none
can be until Glance, Assist and Ambient are installed there.
The adapters are also run against a real, private bus daemon by `tests/component/test_real_bus.py`.

Before starting: Remote Settings, About, shows a version newer than 0.4.1, and
`journalctl --user -u bigscreen-remote -f` is open over SSH.

1. Nothing changed for an existing config: with the config as it was, every button does what it
   did (lights tap and hold, power, volume, arrows, OK, Back, Home).
2. Put the example from `config/config.example.toml` into `config.toml` with the key of a spare
   button (`bigscreen-remote keys` names it), then `bigscreen-remote check-config`. The log says
   `Config reloaded`.
3. With **nothing** on screen from Glance (`busctl --user get-property org.bigscreen.Glance
   /org/bigscreen/Glance org.bigscreen.Glance State` says `idle`), press the button: it does
   exactly what it did before step 2 (for a key no app uses: nothing). No `Button ...: press`
   line appears in the log.
4. Show a passive camera overlay (from Home Assistant, or `plasma-glance show ...`); `State` is
   `passive`. Press the same button: the overlay becomes full screen, and the log says
   `Button info: press`.
5. Press it again while the overlay is full screen: it becomes small again.
6. With an experience open full screen, press **Back** on the remote: Glance closes it and the
   app that was open before has the focus again. Nothing about Back is in the config for this.
7. Stop Glance (`systemctl --user stop` its unit) and press the button: as in step 3. Start
   Glance again, show an overlay, press: as in step 4, without restarting `bigscreen-remote`.
8. Hold the button down while a passive overlay disappears by itself, then let go: nothing is
   sent to the app underneath (the press was decided when the button went down).
9. In Remote Settings, give a button "Assistant: listen", then "Open TV controls", "Screensaver:
   start": each does it. With the component not installed, the press does nothing and the log
   has one line, `... refused: org.freedesktop.DBus.Error.ServiceUnknown`. With it installed but
   stopped, the press starts it (D-Bus activation); a `when` entry never does.
10. In Remote Settings, open the button of step 2: the page says "2 actions set in the file".
    Change another button there, then look at `config.toml`: `[state.glance]` and the `when`
    list are still in it, and step 4 still works.
11. An install of 0.4.1 made from the old address (`shreyasajj/bigscreen-remote`) updates to this
    release with `bigscreen-remote update`, and `bigscreen-remote update` after that says it is
    the latest version (it now asks the new address).
12. Remote Settings shows the new groups Assistant, Overlays and Screensaver in the ready-made
    list, and the button page of step 10 can be left with Back.

## Back: still to do on the TV, with the owner present

Done without hardware: every row of README "Back" in the router with fake states
(`tests/unit/test_router_back.py`); the switch in the settings app (`tests/unit/test_settings_back.py`);
the daemon end to end with stand-in Assist and Glance on a stand-in bus
(`tests/component/test_daemon.py`); on a private bus, Assist's `Presented` flipping through
`PropertiesChanged` and the next Back following it, and following the state never starting
Assist (`tests/component/test_back_bus.py`). The KWin scripts were run in a nested
`kwin_wayland --virtual` on the TV with private folders and bus, with a layer-shell window of
scope `desktop` standing in for the home screen: the app window is reported as `app`, the
desktop window as `launcher` once the app is minimized, an exclusive overlay as `other`,
`focus-previous.js` brings the minimized app back, and a closed window is reported. Not checked:
that Plasma Bigscreen's own home screen is reported as `launcher`.

Before starting: Assist with `Presented` and the `back` command installed, Remote Settings →
**Back closes the assistant** switched on (the row says On), and
`journalctl --user -u bigscreen-remote -f` open over SSH.

1. Open a card in Glance (for example a camera, expanded), with the assistant also on screen.
   Back: the card closes to its small overlay; the assistant stays. The log has no `Button back`
   line.
2. With only the assistant's answer on screen: Back makes it small or puts it away (the log says
   `Button back: press`); the app underneath has the focus and did not get a Back (a video keeps
   playing, a menu stays where it was).
3. In an app (Kodi, a browser), press Home, then Back: the same app comes back, where it was.
4. Close every app, go to the home screen, Back: the home screen does what it does without the
   remote (it opens its menu). Same after locking and unlocking the session with an app minimized.
5. `systemctl --user stop plasma-assist.service`, then Back in an app: the app gets Back as normal.
6. Switch it off again in Remote Settings: `config.toml` has no `[state.assist_presented]` and no
   `when` on Back (unless written by hand), and Back is the plain key everywhere.
