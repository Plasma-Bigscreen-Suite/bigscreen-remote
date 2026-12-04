import pytest
from dbus_next import DBusError
from dbus_next.constants import RequestNameReply
from dbus_next.service import ServiceInterface

from bigscreen_remote.adapters.dbus_api import NAME, PATH, NameTaken, RemoteInterface, serve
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
