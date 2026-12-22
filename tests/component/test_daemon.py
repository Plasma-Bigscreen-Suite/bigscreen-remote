import asyncio
import contextlib
import functools
import json
import logging
import os
import signal
import sys
from pathlib import Path

import pytest

from bigscreen_remote import daemon as daemon_module
from bigscreen_remote import keycodes
from bigscreen_remote.adapters.dbus_api import NameTaken
from bigscreen_remote.adapters.evdev_io import EvdevIO
from bigscreen_remote.adapters.kwin import FOCUS_SCRIPT_NAME, focus_script_path
from bigscreen_remote.cec.client import CecClient
from bigscreen_remote.cec.frames import Frame
from bigscreen_remote.cec.tv import Power
from bigscreen_remote.config import ConfigError
from bigscreen_remote.daemon import AsyncioClock, Daemon, SubprocessRunner
from tests.component.test_dbus_api import call
from tests.fake_dbus import FakeMessageBus, FakePeer, reply
from tests.fake_dbus import signal as dbus_signal
from tests.fake_evdev import EV_KEY, EV_SYN, FakeEvdev

FIXTURES = Path(__file__).parents[1] / "fixtures"
FAKE = [sys.executable, str(FIXTURES / "fake_cec_client.py")]
K = keycodes.code
UP, ENTER, F5, VOLUP = K("KEY_UP"), K("KEY_ENTER"), K("KEY_F5"), K("KEY_VOLUMEUP")
MANAGER = "org.freedesktop.login1.Manager"
BUTTON = "[buttons.a]\nkey = 'KEY_F5'\nglobal = { tap = { keys = ['KEY_ENTER'] } }\n"


class Harness:
    def __init__(
        self, tmp_path, text="", *, power="00", cec_flags=(), session="ok", wait_power=True, **options
    ):
        self.wait_power = wait_power
        self.tmp = tmp_path
        self.path = tmp_path / "config.toml"
        self.path.write_text(text)
        self.log = tmp_path / "cec.log"
        self.evdev = FakeEvdev()
        self.kbd = self.evdev.add("/dev/input/event3", "XING WEI", capabilities={EV_KEY: [UP, ENTER, F5]})
        self.session = FakeMessageBus()
        self.session.replies["loadScript"] = reply(1)
        self.system = FakeMessageBus()
        self.system.replies["Inhibit"] = self._inhibit
        self.fds: list[int] = []
        self.argvs: list[list[str]] = []
        self.session_mode = session
        options.setdefault("mtime_poll_s", 30)
        options.setdefault("suspend_settle_s", 0.05)
        self.daemon = Daemon(
            self.path,
            io_factory=functools.partial(EvdevIO, evdev=self.evdev, rescan_s=0.01),
            client_factory=functools.partial(CecClient, backoff=(0.01,)),
            client_argv=lambda cec: self._argv(cec, power, cec_flags),
            session_bus_factory=self._session,
            system_bus_factory=self._system,
            **options,
        )

    def _argv(self, cec, power, flags):
        argv = [*FAKE, "--log", str(self.log), "--power", power, *flags, "-o", cec.osd_name]
        self.argvs.append(argv)
        return argv

    def _inhibit(self, message):
        read_end, write_end = os.pipe()
        os.close(write_end)
        self.fds.append(read_end)
        return reply(0, unix_fds=[read_end])

    async def _session(self):
        if self.session_mode == "down":
            raise OSError("no session bus")
        return self.session

    async def _system(self):
        return self.system

    async def __aenter__(self):
        self.task = asyncio.create_task(self.daemon.run())
        await asyncio.wait_for(self.daemon.ready.wait(), 5)
        await self.until(lambda: self.daemon.io.devices)
        if self.wait_power:
            await self.until(lambda: self.daemon.tv.power is not Power.UNKNOWN)
        return self

    async def __aexit__(self, *exc):
        self.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.task
        for fd in self.fds:
            with contextlib.suppress(OSError):
                os.close(fd)

    async def until(self, condition, within=5.0):
        async with asyncio.timeout(within):
            while not condition():  # noqa: ASYNC110 - polls state the daemon gives no event for
                await asyncio.sleep(0.01)

    async def settle(self, seconds=0.05):
        await asyncio.sleep(seconds)

    def cec(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    @property
    def clone(self):
        return self.evdev.clone_of(self.kbd.path)

    def keys(self, device=None):
        written = (device or self.clone).written
        return [(code, value) for type_, code, value in written if type_ == EV_KEY]

    def rewrite(self, text):
        self.path.write_text(text)
        stamp = self.path.stat().st_mtime + 5
        os.utime(self.path, (stamp, stamp))


async def test_key_flows_from_evdev_to_uinput(tmp_path):
    async with Harness(tmp_path) as h:
        h.kbd.feed(EV_KEY, UP, 1)
        h.kbd.feed(EV_SYN, 0, 0)
        h.kbd.feed(EV_KEY, UP, 0)
        await h.until(lambda: len(h.clone.written) == 3)
        assert h.clone.written == [(EV_KEY, UP, 1), (EV_SYN, 0, 0), (EV_KEY, UP, 0)]


async def test_volume_key_reaches_the_cec_client_stdin(tmp_path):
    async with Harness(tmp_path, "[cec]\nvolume_target = 'tv'") as h:
        h.kbd.feed(EV_KEY, VOLUP, 1)
        h.kbd.feed(EV_KEY, VOLUP, 0)
        await h.until(lambda: "tx 10:45" in h.cec())
        assert "tx 10:44:41" in h.cec()
        assert h.clone.written == []


async def test_tv_in_standby_first_press_is_swallowed_and_on_is_sent(tmp_path):
    async with Harness(tmp_path, power="01") as h:
        assert h.daemon.tv.power is Power.STANDBY
        h.kbd.feed(EV_KEY, ENTER, 1)
        h.kbd.feed(EV_KEY, ENTER, 0)
        await h.until(lambda: "as" in h.cec())
        assert h.cec().index("on 0") < h.cec().index("as")
        assert h.clone.written == []


async def test_navigation_interface_presses_on_the_action_keyboard(tmp_path):
    async with Harness(tmp_path) as h:
        path, navigation = h.session.exported[2]
        assert (path, navigation.name) == ("/org/bigscreen/Remote", "org.bigscreen.Remote.Navigation")
        await h.until(lambda: h.evdev.keyboard is not None)
        call(navigation, "Press", "up")
        await h.until(lambda: len(h.keys(h.evdev.keyboard)) == 2)
        assert h.keys(h.evdev.keyboard) == [(UP, 1), (UP, 0)]


async def test_cec_navigation_key_is_emitted_on_the_action_keyboard(tmp_path):
    transcript = tmp_path / "nav.txt"
    transcript.write_text("TRAFFIC: [ 1]\t>> 01:44:01\nTRAFFIC: [ 2]\t>> 01:45\n")
    async with Harness(tmp_path, cec_flags=("--transcript", str(transcript))) as h:
        await h.until(lambda: len(h.keys(h.evdev.keyboard)) == 2)
        assert h.keys(h.evdev.keyboard) == [(UP, 1), (UP, 0)]


async def test_button_action_sends_keys(tmp_path):
    async with Harness(tmp_path, BUTTON) as h:
        h.kbd.feed(EV_KEY, F5, 1)
        await h.until(lambda: len(h.keys(h.evdev.keyboard)) == 2)
        assert h.keys(h.evdev.keyboard) == [(ENTER, 1), (ENTER, 0)]
        assert h.clone.written == []


async def test_sighup_reloads(tmp_path):
    async with Harness(tmp_path) as h:
        h.path.write_text(BUTTON)
        os.kill(os.getpid(), signal.SIGHUP)
        await h.until(lambda: F5 in h.daemon.config.buttons)
        assert F5 in h.daemon.router.config.buttons


async def test_file_change_reloads(tmp_path):
    async with Harness(tmp_path, mtime_poll_s=0.01) as h:
        h.rewrite("[timing]\nhold_ms = 900")
        await h.until(lambda: h.daemon.config.timing.hold_ms == 900)


async def test_bad_reload_keeps_old_config_and_reports(tmp_path, caplog):
    async with Harness(tmp_path, BUTTON) as h:
        h.path.write_text("[timing]\nhold_ms = 0\nbogus = 1")
        with caplog.at_level(logging.ERROR):
            assert (
                h.daemon.reload() == "timing.hold_ms: must be greater than 0\ntiming.bogus: unknown setting"
            )
        assert F5 in h.daemon.config.buttons
        assert "timing.bogus: unknown setting" in caplog.text
        assert "keeping the running config" in caplog.text


async def test_half_written_file_keeps_old_config_then_loads_the_fixed_one(tmp_path, caplog):
    async with Harness(tmp_path, BUTTON, mtime_poll_s=0.01) as h:
        with caplog.at_level(logging.ERROR):
            h.rewrite("[timing\nhold_ms =")
            await h.until(lambda: "invalid TOML" in caplog.text)
            await h.settle()
        assert caplog.text.count("invalid TOML") == 1
        assert F5 in h.daemon.config.buttons
        h.rewrite("[timing]\nhold_ms = 700")
        await h.until(lambda: h.daemon.config.timing.hold_ms == 700)


async def test_deleted_config_file_keeps_the_running_config(tmp_path, caplog):
    async with Harness(tmp_path, BUTTON, mtime_poll_s=0.01) as h:
        with caplog.at_level(logging.ERROR):
            h.path.unlink()
            await h.until(lambda: "cannot read" in caplog.text)
        assert F5 in h.daemon.config.buttons


async def test_reload_with_new_device_ids_regrabs(tmp_path):
    async with Harness(tmp_path) as h:
        other = h.evdev.add("/dev/input/event9", "Other", vendor=0x1234, product=0x5678)
        h.path.write_text("[device]\nvendor = 0x1234\nproduct = 0x5678")
        assert h.daemon.reload() == ""
        await h.until(lambda: other.grabbed)
        assert not h.kbd.grabbed


async def test_reload_while_key_held_releases_it_once(tmp_path):
    async with Harness(tmp_path) as h:
        h.kbd.feed(EV_KEY, UP, 1)
        await h.until(lambda: h.keys() == [(UP, 1)])
        h.path.write_text(BUTTON)
        assert h.daemon.reload() == ""
        h.kbd.feed(EV_KEY, UP, 0)
        await h.settle()
        assert h.keys() == [(UP, 1), (UP, 0)]


async def test_reload_with_new_cec_settings_restarts_the_client(tmp_path):
    async with Harness(tmp_path) as h:
        h.path.write_text("[cec]\nosd_name = 'Den PC'")
        assert h.daemon.reload() == ""
        await h.until(lambda: h.cec().count("START") == 2)
        assert h.argvs[-1][-1] == "Den PC"
        assert h.daemon.client.argv == h.argvs[-1]


async def test_reload_without_cec_changes_keeps_the_client(tmp_path):
    async with Harness(tmp_path) as h:
        h.path.write_text("[timing]\nhold_ms = 700")
        assert h.daemon.reload() == ""
        await h.settle(0.1)
        assert h.cec().count("START") == 1


async def test_dbus_reload_and_properties(tmp_path):
    async with Harness(tmp_path) as h:
        path, interface = h.session.exported[0]
        assert path == "/org/bigscreen/Remote"
        assert h.session.members()[:4] == ["unloadScript", "loadScript", "start", "AddMatch"]
        h.path.write_text("nope = 1")
        assert call(interface, "Reload") == "nope: unknown section"
        assert interface.TvPower == "on"
        call(interface, "ReportActiveApp", "org.kde.dolphin")
        assert h.daemon.apps.active_app == "org.kde.dolphin"


async def test_tv_state_change_is_announced_on_dbus(tmp_path):
    async with Harness(tmp_path) as h:
        interface = h.session.exported[0][1]
        emitted = []
        interface.emit_properties_changed = emitted.append
        h.daemon.tv.on_frame(Frame.parse("0f:36"), False)
        assert {"TvPower": "standby"} in emitted


async def test_device_lost_releases_held_keys(tmp_path):
    async with Harness(tmp_path) as h:
        clone = h.clone
        h.kbd.feed(EV_KEY, UP, 1)
        await h.until(lambda: h.keys(clone) == [(UP, 1)])
        h.kbd.unplug()
        del h.evdev.nodes[h.kbd.path]
        await h.until(lambda: clone.closed)
        assert h.keys(clone) == [(UP, 1), (UP, 0)]


async def test_suspend_releases_keys_and_sends_standby(tmp_path):
    async with Harness(tmp_path) as h:
        h.kbd.feed(EV_KEY, UP, 1)
        await h.until(lambda: h.keys() == [(UP, 1)])
        h.system.emit(dbus_signal(MANAGER, "PrepareForSleep", True))
        await h.until(lambda: "standby 0" in h.cec())
        assert h.keys() == [(UP, 1), (UP, 0)]
        assert h.system.calls[1][1][:2] == ("sleep", "bigscreen-remote")


async def test_suspend_without_standby_setting_sends_nothing(tmp_path):
    async with Harness(tmp_path, "[sleep]\nstandby_tv_on_suspend = false") as h:
        h.system.emit(dbus_signal(MANAGER, "PrepareForSleep", True))
        await h.settle(0.2)
        assert "standby 0" not in h.cec()


async def test_resume_restarts_cec_powers_on_runs_commands_and_reclaims(tmp_path):
    marker = tmp_path / "resumed"
    text = (
        f"[sleep]\nresume_commands = [['{sys.executable}', '-c', "
        f"\"open(r'{marker}', 'w').close()\"]]\nreclaim_gaps_s = [0.05, 0.05]\nresume_delay_s = 0.05"
    )
    async with Harness(tmp_path, text) as h:
        before = len(h.cec())
        h.system.emit(dbus_signal(MANAGER, "PrepareForSleep", False))
        await h.until(lambda: h.cec()[before:].count("as") == 3 and marker.exists())
        after = h.cec()[before:]
        assert after[0] == "START"
        assert after.index("on 0") < after.index("as")


async def test_resume_gives_up_waiting_for_cec(tmp_path, caplog):
    async with Harness(tmp_path, cec_flags=("--refuse-start",), wait_power=False, resume_wait_s=0.1) as h:
        with caplog.at_level(logging.WARNING):
            h.system.emit(dbus_signal(MANAGER, "PrepareForSleep", False))
            await h.until(lambda: "CEC did not come back" in caplog.text)


async def test_session_bus_unavailable_still_passes_keys(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        async with Harness(tmp_path, session="down") as h:
            h.kbd.feed(EV_KEY, UP, 1)
            await h.until(lambda: h.keys() == [(UP, 1)])
            assert h.daemon.interface is None
    assert "session bus" in caplog.text


async def test_kwin_trouble_is_logged_and_the_daemon_carries_on(tmp_path, caplog):
    harness = Harness(tmp_path)
    harness.session.replies["AddMatch"] = OSError("bus hiccup")
    with caplog.at_level(logging.WARNING):
        async with harness as h:
            h.kbd.feed(EV_KEY, UP, 1)
            await h.until(lambda: h.keys() == [(UP, 1)])
    assert "Cannot follow the focused app" in caplog.text


async def test_system_bus_unavailable_still_passes_keys(tmp_path, caplog):
    harness = Harness(tmp_path)

    async def down():
        raise OSError("no system bus")

    harness.daemon.system_bus_factory = down
    with caplog.at_level(logging.WARNING):
        async with harness as h:
            h.kbd.feed(EV_KEY, UP, 1)
            await h.until(lambda: h.keys() == [(UP, 1)])
    assert "Cannot watch for sleep" in caplog.text


async def test_name_taken_makes_run_fail(tmp_path):
    from dbus_next.constants import RequestNameReply

    harness = Harness(tmp_path)
    harness.session.name_reply = RequestNameReply.EXISTS
    with pytest.raises(NameTaken):
        await harness.daemon.run()
    assert not harness.kbd.grabbed


async def test_invalid_config_at_start_makes_run_fail(tmp_path):
    with pytest.raises(ConfigError):
        await Harness(tmp_path, "nope = 1").daemon.run()


async def test_input_failure_makes_run_fail(tmp_path):
    harness = Harness(tmp_path)
    harness.evdev.list_devices = lambda: (_ for _ in ()).throw(RuntimeError("evdev broke"))
    with pytest.raises(RuntimeError, match="evdev broke"):
        await harness.daemon.run()


async def test_shutdown_releases_keys_ungrabs_and_stops_the_child(tmp_path):
    async with Harness(tmp_path) as h:
        clone = h.clone
        pid = h.daemon.client.pid
        h.kbd.feed(EV_KEY, UP, 1)
        await h.until(lambda: h.keys(clone) == [(UP, 1)])
    assert h.keys(clone) == [(UP, 1), (UP, 0)]
    assert not h.kbd.grabbed and clone.closed
    assert h.session.disconnected and h.system.disconnected
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


async def test_sigterm_shuts_down_cleanly(tmp_path):
    async with Harness(tmp_path) as h:
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(h.task, 5)
        assert h.task.exception() is None
        assert not h.kbd.grabbed


async def test_default_bus_factories_connect_the_right_buses(monkeypatch):
    made = []

    class Bus:
        def __init__(self, **options):
            made.append(options)

        async def connect(self):
            return self

    monkeypatch.setattr(daemon_module, "MessageBus", Bus)
    await daemon_module.session_bus()
    await daemon_module.system_bus()
    assert made == [
        {"bus_type": daemon_module.BusType.SESSION},
        {"bus_type": daemon_module.BusType.SYSTEM, "negotiate_unix_fd": True},
    ]


async def test_clock_runs_callbacks_and_cancels():
    clock = AsyncioClock()
    ran = []
    clock.call_later(0.01, lambda: ran.append("a"))
    clock.call_later(0.01, lambda: ran.append("b")).cancel()
    start = clock.now()
    await asyncio.sleep(0.05)
    assert ran == ["a"]
    assert clock.now() > start


async def test_runner_runs_a_command(tmp_path):
    marker = tmp_path / "ran"
    runner = SubprocessRunner()
    assert runner.start([sys.executable, "-c", f"open(r'{marker}', 'w').close()"], timeout_s=5, owner="a")
    await runner.wait()
    assert marker.exists()


async def test_runner_refuses_a_second_command_for_the_same_button(tmp_path):
    runner = SubprocessRunner()
    sleeper = [sys.executable, "-c", "import time; time.sleep(30)"]
    assert runner.start(sleeper, timeout_s=0.3, owner="a") is True
    assert runner.start(sleeper, timeout_s=0.3, owner="a") is False
    assert runner.start(sleeper, timeout_s=0.3, owner="b") is True
    await runner.wait()
    assert runner.start([sys.executable, "-c", "pass"], timeout_s=5, owner="a") is True
    await runner.wait()


async def test_runner_kills_after_timeout(tmp_path, caplog):
    marker = tmp_path / "survived"
    code = f"import time; time.sleep(0.5); open(r'{marker}', 'w').close()"
    runner = SubprocessRunner()
    with caplog.at_level(logging.WARNING):
        runner.start([sys.executable, "-c", code], timeout_s=0.1, owner="a")
        await runner.wait()
    await asyncio.sleep(0.6)
    assert not marker.exists()
    assert "still running after 0.1 s" in caplog.text


async def test_runner_missing_program_returns_false(caplog):
    with caplog.at_level(logging.WARNING):
        assert SubprocessRunner().start(["no-such-program-xyz"], timeout_s=1, owner="a") is False
    assert "no-such-program-xyz" in caplog.text


async def test_runner_program_that_cannot_be_executed_is_logged(tmp_path, caplog):
    script = tmp_path / "broken"
    script.write_text("#!/no/such/interpreter\n")
    script.chmod(0o755)
    runner = SubprocessRunner()
    with caplog.at_level(logging.WARNING):
        assert runner.start([str(script)], timeout_s=1, owner="a") is True
        await runner.wait()
    assert "Cannot run" in caplog.text


async def test_runner_cancel_kills_running_commands(tmp_path):
    runner = SubprocessRunner()
    runner.start([sys.executable, "-c", "import time; time.sleep(30)"], timeout_s=60, owner="a")
    await asyncio.sleep(0.2)
    await runner.close()
    assert runner.start([sys.executable, "-c", "pass"], timeout_s=5, owner="a") is True
    await runner.wait()


async def test_settings_interface_changes_the_running_config(tmp_path):
    async with Harness(tmp_path) as h:
        path, settings = h.session.exported[1]
        assert (path, settings.name) == ("/org/bigscreen/Remote", "org.bigscreen.Remote.Settings")
        command = {
            "op": "set_action",
            "button": "star",
            "key": "KEY_F5",
            "scope": "global",
            "slot": "tap",
            "action": {"preset": "tv-mute", "value": ""},
        }
        assert call(settings, "Apply", json.dumps(command)) == ""
        assert h.daemon.config.buttons[F5].name == "star"
        state = json.loads(call(settings, "GetState"))
        assert state["buttons"][0]["scopes"][0]["tap"]["label"] == "Mute"
        assert state["active_app"] == ""
        h.daemon.apps.report("org.kde.dolphin")
        assert json.loads(call(settings, "GetState"))["active_app"] == "org.kde.dolphin"


async def test_settings_files_sit_next_to_the_config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    async with Harness(tmp_path) as h:
        settings = h.session.exported[1][1].settings
        assert settings.lights_path == tmp_path / "lights.toml"
        assert settings.preset_paths[-1] == tmp_path / "presets.toml"
        assert settings.app_dirs[0] == tmp_path / "share"


async def test_capture_key_takes_the_next_press_from_the_remote(tmp_path):
    async with Harness(tmp_path) as h:
        settings = h.session.exported[1][1]
        task = asyncio.ensure_future(call(settings, "CaptureKey", 5.0))
        await asyncio.sleep(0)
        h.kbd.feed(EV_KEY, F5, 1)
        h.kbd.feed(EV_KEY, F5, 0)
        assert await task == "KEY_F5"
        assert h.clone.written == []


# dbus actions and state conditions, with a stand-in Glance on the session bus

GLANCE_STATE = """
[state.glance]
service = "org.bigscreen.Glance"
path = "/org/bigscreen/Glance"
interface = "org.bigscreen.Glance"
property = "State"
"""
EXPAND = (
    "{ dbus = { service = 'org.bigscreen.Glance', path = '/org/bigscreen/Glance', "
    "interface = 'org.bigscreen.Glance', method = 'Execute', "
    'args = [\'{"id": "{id}", "command": "COMMAND"}\'] } }'
)
CONTEXT = (
    GLANCE_STATE
    + "[buttons.info]\nkey = 'KEY_F5'\nwhen = [\n"
    + f"  {{ state = 'glance', equals = 'passive', tap = {EXPAND.replace('COMMAND', 'expand')} }},\n"
    + f"  {{ state = 'glance', equals = 'fullscreen', tap = {EXPAND.replace('COMMAND', 'minimize')} }},\n"
    + "]\n"
)


def glance(h, state):
    peer = FakePeer(h.session, "org.bigscreen.Glance", "/org/bigscreen/Glance", State=state)
    peer.method("Execute")
    return peer


def commands(peer):
    return [json.loads(body[0])["command"] for _, body in peer.executed]


async def tap(h, code):
    h.kbd.feed(EV_KEY, code, 1)
    h.kbd.feed(EV_SYN, 0, 0)
    h.kbd.feed(EV_KEY, code, 0)
    h.kbd.feed(EV_SYN, 0, 0)


async def test_one_button_expands_then_minimizes_glance_and_is_a_plain_key_otherwise(tmp_path):
    harness = Harness(tmp_path, CONTEXT)
    peer = glance(harness, "passive")
    async with harness as h:
        await h.until(lambda: h.daemon.states.value("glance") == "passive")
        await tap(h, F5)
        await h.until(lambda: len(peer.executed) == 1)
        peer.set("State", "fullscreen")
        await tap(h, F5)
        await h.until(lambda: len(peer.executed) == 2)
        assert commands(peer) == ["expand", "minimize"]
        ids = {json.loads(body[0])["id"] for _, body in peer.executed}
        assert len(ids) == 2 and all(1 <= len(one) <= 128 for one in ids)
        assert h.keys() == [], "the app underneath gets nothing"

        peer.set("State", "idle")
        await tap(h, F5)
        await h.until(lambda: h.keys() == [(F5, 1), (F5, 0)])
        peer.stop()
        await tap(h, F5)
        await h.until(lambda: len(h.keys()) == 4)
        assert len(peer.executed) == 2


async def test_a_reload_follows_the_states_of_the_new_config(tmp_path):
    harness = Harness(tmp_path, BUTTON)
    glance(harness, "passive")
    async with harness as h:
        assert h.daemon.states.value("glance") is None
        h.path.write_text(CONTEXT)
        assert h.daemon.reload() == ""
        await h.until(lambda: h.daemon.states.value("glance") == "passive")


async def test_without_a_session_bus_the_button_is_a_plain_key(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        async with Harness(tmp_path, CONTEXT, session="down") as h:
            await tap(h, F5)
            await h.until(lambda: h.keys() == [(F5, 1), (F5, 0)])
    assert "no D-Bus actions and no state conditions" in caplog.text


async def test_a_dbus_action_without_a_session_bus_is_logged(tmp_path, caplog):
    text = f"[buttons.info]\nkey = 'KEY_F5'\nglobal = {{ tap = {EXPAND.replace('COMMAND', 'expand')} }}\n"
    with caplog.at_level(logging.WARNING):
        async with Harness(tmp_path, text, session="down") as h:
            await tap(h, F5)
            await h.until(lambda: "D-Bus call of button info not made" in caplog.text)
            assert h.keys() == []


def back_routing(key="KEY_F5"):
    from bigscreen_remote import back
    from bigscreen_remote.tomlwriter import dumps

    return dumps(
        {"state": back.STATES, "buttons": {"back": {"key": key, "when": back.ENTRIES}}}, inline_depth=4
    )


async def test_back_routing_end_to_end(tmp_path):
    """Assist on screen: its back command. The home screen over an app: KWin brings it back.
    A Glance card with the keyboard, or nothing at all: the key as normal."""
    harness = Harness(tmp_path, back_routing())
    assist = FakePeer(
        harness.session, "org.bigscreen.Assist", "/org/bigscreen/Assist", unique=":1.60", Presented=True
    )
    assist.method("Execute")
    glance_peer = FakePeer(harness.session, "org.bigscreen.Glance", "/org/bigscreen/Glance", State="passive")
    async with harness as h:
        await h.until(lambda: h.daemon.states.value("assist_presented") == "true")
        await h.until(lambda: h.daemon.states.value("glance") == "passive")
        await tap(h, F5)
        await h.until(lambda: len(assist.executed) == 1)
        assert json.loads(assist.executed[0][1][0])["command"] == "back"
        assert h.keys() == []

        assist.set("Presented", False)
        call(h.daemon.interface, "ReportActiveWindow", "w-kodi", "app")
        call(h.daemon.interface, "ReportActiveWindow", "w-home", "launcher")
        await tap(h, F5)
        await h.until(lambda: h.session.calls[-1] == ("start", ()))
        assert ("loadScript", (focus_script_path(), FOCUS_SCRIPT_NAME)) in h.session.calls
        assert h.keys() == []

        glance_peer.set("State", "interactive")
        await tap(h, F5)
        await h.until(lambda: h.keys() == [(F5, 1), (F5, 0)])
        call(h.daemon.interface, "ReportWindowClosed", "w-kodi")
        glance_peer.set("State", "idle")
        await tap(h, F5)
        await h.until(lambda: len(h.keys()) == 4)
        assert len(assist.executed) == 1
