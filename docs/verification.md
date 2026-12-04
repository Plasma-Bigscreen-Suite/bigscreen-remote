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
