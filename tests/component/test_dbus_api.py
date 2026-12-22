import asyncio
import json

import pytest
from dbus_next import DBusError
from dbus_next.constants import RequestNameReply
from dbus_next.service import ServiceInterface

from bigscreen_remote import keycodes
from bigscreen_remote.adapters.dbus_api import (
    NAME,
    NAVIGATION_KEYS,
    PATH,
    NameTaken,
    NavigationInterface,
    RemoteInterface,
    SettingsInterface,
    capture_timeout,
    serve,
)
from bigscreen_remote.adapters.kwin import KwinApps
from bigscreen_remote.cec.frames import Frame
from bigscreen_remote.cec.tv import Tv
from bigscreen_remote.config import CecConfig, WakeConfig
from tests.fake_dbus import FakeMessageBus
from tests.fakes import FakeBus, FakeClock


def call(interface, member, *args):
    """Call a D-Bus method the way the bus would: by its D-Bus name, on the undecorated function."""
    methods = {m.name: m.fn for m in ServiceInterface._get_methods(interface)}
    return methods[member](interface, *args)


def make(reload=lambda: ""):
    bus = FakeBus()
    tv = Tv(bus, cec=CecConfig(), wake=WakeConfig(), clock=FakeClock(), on_nav_key=print, on_change=print)
    apps = KwinApps()
    interface = RemoteInterface(tv, apps, reload)
    emitted = []
    interface.emit_properties_changed = emitted.append
    return interface, tv, bus, apps, emitted


def test_names():
    assert (NAME, PATH) == ("org.bigscreen.Remote", "/org/bigscreen/Remote")
    assert make()[0].name == "org.bigscreen.Remote"


def test_methods_call_the_tv():
    interface, tv, bus, _, _ = make()
    tv.on_frame(Frame.parse("10:8f"), True)
    for member in ("PowerOn", "Standby", "MakeActiveSource", "VolumeUp", "VolumeDown", "Mute"):
        call(interface, member)
    assert bus.sent == [
        "on 0",
        "standby 0",
        "as",
        "tx 10:44:41",
        "tx 10:45",
        "tx 10:44:42",
        "tx 10:45",
        "tx 10:44:43",
        "tx 10:45",
    ]


def test_send_cec_validates_the_frame():
    interface, _, bus, _, _ = make()
    call(interface, "SendCec", " 1F:82:10:00 ")
    assert bus.sent == ["tx 1f:82:10:00"]
    with pytest.raises(DBusError) as error:
        call(interface, "SendCec", "zz; rm -rf /")
    assert error.value.type == "org.bigscreen.Remote.Error.InvalidFrame"
    assert bus.sent == ["tx 1f:82:10:00"]


def test_report_active_app_updates_the_tracker_and_the_property():
    interface, _, _, apps, emitted = make()
    call(interface, "ReportActiveApp", "org.kde.dolphin")
    assert apps.active_app == "org.kde.dolphin"
    assert interface.ActiveApp == "org.kde.dolphin"
    assert emitted[-1] == {"ActiveApp": "org.kde.dolphin"}
    call(interface, "ReportActiveApp", "")
    assert apps.active_app is None
    assert interface.ActiveApp == ""


def test_the_kwin_script_reports_windows_and_the_focus_script_asks_for_one():
    interface, _, _, apps, emitted = make()
    call(interface, "ReportActiveWindow", "w-kodi", "app")
    call(interface, "ReportActiveWindow", "w-home", "launcher")
    assert apps.previous_app == "true"
    assert call(interface, "PreviousWindow") == "w-kodi"
    call(interface, "ReportWindowClosed", "w-kodi")
    assert apps.previous_app == "false"
    assert call(interface, "PreviousWindow") == ""
    assert emitted == []


def test_properties_reflect_tv_state():
    interface, tv, bus, _, _ = make()
    assert (interface.TvPower, interface.ActiveSource, interface.CecConnected) == ("unknown", "unknown", True)
    tv.on_frame(Frame.parse("01:90:00"), False)
    tv.on_frame(Frame.parse("1f:82:10:00"), True)
    assert (interface.TvPower, interface.ActiveSource) == ("on", "self")
    tv.on_frame(Frame.parse("0f:36"), False)
    tv.on_frame(Frame.parse("4f:82:20:00"), False)
    assert (interface.TvPower, interface.ActiveSource) == ("standby", "other")
    bus.connected = False
    assert interface.CecConnected is False


def test_notify_emits_only_changed_properties():
    interface, tv, _, _, emitted = make()
    interface.notify()
    assert emitted == []
    tv.on_frame(Frame.parse("01:90:00"), False)
    interface.notify()
    interface.notify()
    assert emitted == [{"TvPower": "on"}]


def test_reload_returns_error_text():
    assert call(make(lambda: "timing.hold_ms: must be greater than 0")[0], "Reload") == (
        "timing.hold_ms: must be greater than 0"
    )
    assert call(make()[0], "Reload") == ""


async def test_serve_exports_and_takes_the_name():
    bus = FakeMessageBus()
    interface = make()[0]
    await serve(bus, interface)
    assert bus.exported == [(PATH, interface)]
    assert bus.requested == [NAME]


async def test_serve_raises_when_name_is_taken():
    bus = FakeMessageBus()
    bus.name_reply = RequestNameReply.EXISTS
    with pytest.raises(NameTaken, match="already running"):
        await serve(bus, make()[0])


class FakeSettings:
    def __init__(self):
        self.applied = []

    def state(self):
        return {"buttons": [], "name": "é"}

    def apply(self, command):
        self.applied.append(command)
        return "problem" if command.get("op") == "bad" else ""


class FakeCapture:
    def __init__(self):
        self.listener = None
        self.cancelled = 0

    def capture(self, listener):
        self.listener = listener

    def cancel_capture(self):
        self.cancelled += 1
        self.listener = None


def make_settings():
    settings, router = FakeSettings(), FakeCapture()
    return SettingsInterface(settings, router), settings, router


def test_settings_interface_name():
    assert make_settings()[0].name == "org.bigscreen.Remote.Settings"


def test_get_state_is_json():
    interface, _, _ = make_settings()
    assert json.loads(call(interface, "GetState")) == {"buttons": [], "name": "é"}


def test_apply_passes_the_decoded_command_and_returns_the_result():
    interface, settings, _ = make_settings()
    assert call(interface, "Apply", '{"op": "remove", "button": "a"}') == ""
    assert call(interface, "Apply", '{"op": "bad"}') == "problem"
    assert settings.applied == [{"op": "remove", "button": "a"}, {"op": "bad"}]


def test_apply_refuses_what_is_not_json():
    interface, settings, _ = make_settings()
    assert call(interface, "Apply", "{nope") == "command: is not JSON"
    assert settings.applied == []


async def test_capture_key_returns_the_key_pressed():
    interface, _, router = make_settings()
    task = asyncio.ensure_future(call(interface, "CaptureKey", 5.0))
    await asyncio.sleep(0)
    router.listener("KEY_F7")
    router.listener("KEY_F8")  # a late second report must not break anything
    assert await task == "KEY_F7"
    assert router.cancelled == 0


async def test_capture_key_gives_up_after_the_timeout():
    interface, _, router = make_settings()
    assert await call(interface, "CaptureKey", 0.01) == ""
    assert router.cancelled == 1


@pytest.mark.parametrize(("asked", "used"), [(-5.0, 0.1), (0.0, 0.1), (5.0, 5.0), (900.0, 30.0)])
def test_capture_timeout_is_kept_within_bounds(asked, used):
    assert capture_timeout(asked) == used


async def test_serve_exports_every_interface_on_the_same_path():
    bus = FakeMessageBus()
    interface, settings = make()[0], make_settings()[0]
    await serve(bus, interface, settings)
    assert bus.exported == [(PATH, interface), (PATH, settings)]


def test_volume_target_follows_the_config():
    interface, tv, _, _, _ = make()
    assert interface.VolumeTarget == "auto"
    tv.cec = CecConfig(volume_target="audio")
    assert interface.VolumeTarget == "audio"


def test_navigation_presses_and_releases_only_the_seven_keys():
    pressed = []
    navigation = NavigationInterface(lambda code, down: pressed.append((code, down)))
    assert navigation.name == "org.bigscreen.Remote.Navigation"
    assert navigation.Keys == ["up", "down", "left", "right", "ok", "back", "home"]
    for key in navigation.Keys:
        call(navigation, "Press", key)
    codes = [keycodes.code(NAVIGATION_KEYS[key]) for key in navigation.Keys]
    assert pressed == [(code, down) for code in codes for down in (True, False)]
    assert keycodes.code("KEY_ENTER") in codes and keycodes.code("KEY_HOMEPAGE") in codes


@pytest.mark.parametrize("key", ["KEY_POWER", "power", "OK", "", "text", "up down", "volup", "tx 10:36"])
def test_navigation_refuses_every_other_key(key):
    pressed = []
    navigation = NavigationInterface(lambda code, down: pressed.append((code, down)))
    with pytest.raises(DBusError) as error:
        call(navigation, "Press", key)
    assert error.value.type == "org.bigscreen.Remote.Error.InvalidKey"
    assert pressed == []
