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
9. In Remote Settings, give a button "Assistant: listen", then "Open Glance quick menu", "Screensaver:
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

## Press twice: still to do on the TV, with the owner present

Done without hardware: the router's double tap with a fake clock (`tests/unit/test_router_double.py`),
and on a private bus that can start a stand-in Glance (`tests/component/test_activation.py`): a
double tap through the real router and the real `dbus` action starts the stand-in and sends it
exactly one `Execute` `{"command": "open", "experience": "tv-controls"}` with a new id; a single
tap sends it nothing and does not start it; a call made as a button is let go does not start it.
On the TV, `~/.local/share/dbus-1/services/org.bigscreen.Glance.service` starts Glance through
systemd (`SystemdService=plasma-glance.service`), which a private test bus cannot follow.

Before starting: the assistant's button has "Assistant: listen, or stop" on Press and "Open Glance
quick menu" on Press twice (Remote Settings: Buttons → the button → Press twice → Overlays → Open
Glance quick menu), and `journalctl --user -u bigscreen-remote -f` is open over SSH.

1. Press the button twice quickly: Glance's quick menu opens, once. The log has one
   `Button ...: double tap` line and no `press` line; the assistant does not start listening.
2. Press it once and wait: after a short pause (0.3 s) the assistant starts listening, as before.
   The log has `Button ...: press` and no `double tap`.
3. If the button has a hold action: hold it, and the hold still does what it did.
4. `systemctl --user stop plasma-glance.service`, check `busctl --user status org.bigscreen.Glance`
   says it is not running, then press the button twice: Glance starts and opens the quick menu.
5. Press it twice, then again within half a second: the menu opens once, then the assistant
   starts after the pause (the third press is a new single press).

## Overlay actions: still to do on the TV, with the owner present

Done without hardware: `inherit` in the config and the router with a fake clock
(`tests/unit/test_config_inherit.py`, `tests/unit/test_router_overlay.py`); what the settings
app writes and refuses (`tests/unit/test_settings_overlay.py`); and on a private bus with a
stand-in Glance that has `State` (`tests/component/test_activation.py`): with `State` `passive`, a
double tap through the real router, the real `[state.glance]` reader and the real `dbus` action
sends exactly one `Execute` `{"command": "dismiss"}` and runs nothing else; with `idle`,
`interactive` or `fullscreen`, with no Glance on the bus, and with a Glance that has no `State`,
the press runs the button's own action and nothing reaches Glance. The settings pages were
rendered off-screen on the TV (`--page button:lights:6`, `--page overlay:lights:double`). Nobody
has pressed a real button with a real overlay on screen yet.

Before starting: Remote Settings, About, shows a release newer than 0.6.5; Glance is installed;
`journalctl --user -u bigscreen-remote -f` is open over SSH. Use a button that has actions of
its own, such as the lights button (press: next mode, hold: off).

1. In Remote Settings: Remote buttons → lights → "While a camera or notification is on screen" →
   Press twice → **Dismiss the overlay**. The row says "Dismiss the overlay", and the list of
   buttons says "Overlay: press twice dismisses".
2. With nothing from Glance on screen (`busctl --user get-property org.bigscreen.Glance
   /org/bigscreen/Glance org.bigscreen.Glance State` says `idle`): press the lights button once.
   The lights change mode at once, as before (no pause). Hold it: the lights go off, as before.
3. Ring the doorbell (or have Home Assistant show the camera); `State` is `passive`. Press the
   lights button twice quickly: the camera overlay goes away, the lights do not change, and the
   log has one `Button lights: double tap` line.
4. Show the camera again. Press the lights button once: after a short pause (0.3 s) the lights
   change mode and the camera stays. Hold it: the lights go off and the camera stays.
5. Set Hold → **Expand the overlay**. Show the camera, hold the button: the camera goes full
   screen. Press Back on the remote: it becomes small again (Glance has the keyboard while
   expanded). Hold the button with the camera full screen: the lights go off (`State` is
   `fullscreen`, so the button is as normal).
6. Remote buttons → Add a button → press a spare button (`KEY_INFO` or similar), name it, then
   "While a camera or notification is on screen" → Press → **Dismiss the overlay**. With nothing
   on screen, that button does what it did before it was added. With the camera up, one press
   closes it.
7. Open the Back button's page (add it if it is not a button): Press and Press twice under "While
   a camera or notification is on screen" cannot be chosen; Hold can. Set Hold → **Dismiss the
   overlay**. With the camera up, a short Back goes to the app underneath (as before) and holding
   Back closes the camera.
8. `systemctl --user stop plasma-glance.service`, press and hold the buttons of steps 1 to 7: each
   does what it does with nothing on screen, and Glance is not started by it.
9. Each of steps 1 to 7 → **As normal** takes it off again; `config.toml` then has no
   `inherit = true` entry left, and `[state.glance]` stays.

### Back with both: the overlay action and "Back closes the assistant"

Done without hardware: `tests/unit/test_combined_when.py` (the settings app in either order, and
the router on what they write). On the TV, after steps 7 above and the Back section's setup:

1. `config.toml` has Back's three routing entries first and the overlay entry after them.
2. Camera up, assistant not on screen, an app in front: hold Back, the camera goes; a short Back
   reaches the app.
3. Camera up and the assistant's answer on screen: Back (short or held) does the assistant's back
   only; the camera stays.
4. Switch "Back closes the assistant" off: holding Back with the camera up still dismisses it.
