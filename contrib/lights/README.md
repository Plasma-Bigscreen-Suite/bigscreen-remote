# The house's lights

Two small scripts for a television PC whose strips (WLED) are driven by HyperHDR (the picture, from
an HDMI capture stick) or by LedFx (the sound). They are outside the `bigscreen_remote` package.
Both read `~/.config/bigscreen-remote/lights.toml` (start from `lights.example.toml`).

| File | Installed as | What it does |
|---|---|---|
| `lights.py` | `~/.local/bin/lights` (by `install.sh`) | `lights cycle` and `lights off`, bound to a button of the remote |
| `hyperhdr_regrab.py` | `~/.local/bin/hyperhdr-regrab` (by hand) | restarts HyperHDR's capture once after the screen comes up |
| `systemd/ledfx.service.d/lights.conf` | a drop-in of the LedFx user unit (by hand) | LedFx starts only when `lights` wants it |
| `systemd/hyperhdr-regrab.service` | a user unit (by hand) | runs `hyperhdr-regrab` after the compositor |

## LedFx runs only while it drives the strips

**The problem.** A paused LedFx is not idle. Its pause (`--pause-all`, or the pause of its API)
only stops the pixels being sent: every virtual with an effect still renders it, about 60 times a
second, and the sound is still captured and analysed. With seven virtuals LedFx 2.2.1 used a fifth
to a third of a processor core all day, while HyperHDR had the strips.

**What the script does.** With `ledfx_service = "ledfx.service"` in `lights.toml`:

- going to HyperHDR or off: `systemctl --user stop ledfx.service` (on every change, as LedFx may
  have been started again since);
- going to LedFx: `systemctl --user start`, wait for its API (`ledfx_start_wait_s`, 15 seconds at
  most), then unpause it if it came up paused. The strips are dark for the few seconds LedFx takes
  to start.

Without `ledfx_service` the script pauses and unpauses LedFx as before.

**The drop-in.** Something else may start LedFx: the unit is enabled at login, and on this
television a root unit (`/etc/systemd/system/ledfx-resume.service`) restarts it after every wake.
While LedFx should run, `lights` keeps the file `$XDG_RUNTIME_DIR/bigscreen-remote/lights-ledfx`;
the drop-in makes any other start a skip (not a failure, so the wake unit's other commands still
run). The file is gone after a reboot, so LedFx stays stopped until the button asks for it.

```sh
mkdir -p ~/.config/systemd/user/ledfx.service.d
cp contrib/lights/systemd/ledfx.service.d/lights.conf ~/.config/systemd/user/ledfx.service.d/
systemctl --user daemon-reload
echo 'ledfx_service = "ledfx.service"' >> ~/.config/bigscreen-remote/lights.toml
```

To go back: remove the line from `lights.toml` and the drop-in, `systemctl --user daemon-reload`,
`systemctl --user start ledfx.service`.

## HyperHDR's capture is restarted after the screen comes up

**The problem.** After a boot the picture HyperHDR captures was cut in pieces that wander, and the
strips showed it; after a suspend and wake it was right. HyperHDR is a system service
(`hyperhdr@USER.service`) and opens the capture stick (MacroSilicon MS2109, `534d:2109`) within
the same second the compositor switches the HDMI output on. In its log every boot looks the same:
about 48 `Unsupported MJPEG/YUV format` errors over two seconds, then 30 frames a second for as
long as that stream lives. Any later start of the stream (a wake, or the lights button switching
HyperHDR off and on) gives the stick's other mode, reported as 60 frames a second, with the right
picture. So the stick has to be started after the picture is there.

**What the script does.** `hyperhdr-regrab` waits for HyperHDR's API (`regrab_wait_s`, 60), waits
for the picture to settle (`regrab_settle_s`, 8), and switches HyperHDR's video grabber off and,
a second later, on. When HyperHDR or its grabber is switched off at that moment it does nothing:
the next switch-on starts the stream anyway. The strips hold their colours for that second.

```sh
install -m 755 contrib/lights/hyperhdr_regrab.py ~/.local/bin/hyperhdr-regrab
cp contrib/lights/systemd/hyperhdr-regrab.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable hyperhdr-regrab.service
```

To check after a reboot: `journalctl --user -u hyperhdr-regrab.service -b` says
`video grabber restarted`, and HyperHDR's log (`journalctl -t hyperhdr -b | grep PERFORMANCE`)
reports `USB: FPS = 60` from then on, not 30.

To go back: `systemctl --user disable hyperhdr-regrab.service` and remove the two files.

With root there is a cleaner way, which makes this unnecessary: start `hyperhdr@USER.service`
itself after the display is up.

In the right mode HyperHDR counts half of the 60 frames as invalid: the stick delivers 30 real
frames a second. Setting the capture to 30 in HyperHDR saves that work; it does not change the
boot problem.
