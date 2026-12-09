import asyncio
import logging
from importlib import resources
from pathlib import Path

from bigscreen_remote.adapters.kwin import SCRIPT_NAME, KwinApps, script_path
from tests.fake_dbus import FakeMessageBus, error, reply, signal


def test_report_empty_string_means_none():
    apps = KwinApps()
    assert apps.active_app is None
    apps.report("org.kde.dolphin")
    assert apps.active_app == "org.kde.dolphin"
    apps.report("")
    assert apps.active_app is None


def test_script_file_is_packaged_and_calls_the_right_name():
    text = Path(script_path()).read_text()
    assert resources.files("bigscreen_remote").joinpath("kwin/active-app.js").is_file()
    for needle in ('"org.bigscreen.Remote"', "/org/bigscreen/Remote", "ReportActiveApp", "windowActivated"):
        assert needle in text
    assert "caption" not in text


async def test_load_unloads_then_loads_and_starts_the_script():
    bus = FakeMessageBus()
    bus.replies["loadScript"] = reply(3)
    assert await KwinApps().load(bus) is True
    assert bus.calls == [
        ("unloadScript", (SCRIPT_NAME,)),
        ("loadScript", (script_path(), SCRIPT_NAME)),
        ("start", ()),
    ]


async def test_load_failure_is_logged_and_active_app_stays_none(caplog):
    for answer in (error("org.freedesktop.DBus.Error.ServiceUnknown"), reply(-1), OSError("bus gone")):
        bus = FakeMessageBus()
        bus.replies["loadScript"] = answer
        apps = KwinApps()
        with caplog.at_level(logging.WARNING):
            assert await apps.load(bus) is False
        assert apps.active_app is None
        assert "start" not in bus.members()
    assert caplog.text.count("Cannot load the KWin script") == 3


async def test_kwin_restart_reloads_the_script():
    bus = FakeMessageBus()
    bus.replies["loadScript"] = reply(1)
    apps = KwinApps()
    await apps.watch(bus)
    assert bus.calls[0][0] == "AddMatch"
    apps.report("org.kde.dolphin")
    bus.emit(signal("org.freedesktop.DBus", "NameOwnerChanged", "org.kde.KWin", ":1.5", ""))
    assert apps.active_app is None
    assert "loadScript" not in bus.members()
    bus.emit(signal("org.freedesktop.DBus", "NameOwnerChanged", "org.kde.KWin", "", ":1.9"))
    await asyncio.sleep(0.01)
    assert bus.members().count("loadScript") == 1


async def test_other_signals_are_ignored():
    bus = FakeMessageBus()
    apps = KwinApps()
    await apps.watch(bus)
    apps.report("org.kde.dolphin")
    bus.emit(signal("org.freedesktop.DBus", "NameOwnerChanged", "org.kde.plasmashell", ":1.5", ""))
    bus.emit(signal("org.freedesktop.DBus", "NameAcquired", "org.kde.KWin"))
    bus.emit(reply())
    assert apps.active_app == "org.kde.dolphin"
    assert bus.members() == ["AddMatch", "AddMatch"]
