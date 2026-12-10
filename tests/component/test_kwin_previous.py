"""The app that was in front before the home screen, as the KWin script reports windows."""

import asyncio
import logging
from importlib import resources
from pathlib import Path

from bigscreen_remote.adapters.kwin import FOCUS_SCRIPT_NAME, KwinApps, focus_script_path, script_path
from tests.fake_dbus import FakeMessageBus, error, reply, signal


def home_over(apps, window="w-kodi"):
    apps.report_window(window, "app")
    apps.report_window("w-home", "launcher")


def test_unknown_until_kwin_reports_a_window():
    apps = KwinApps()
    assert apps.previous_app is None
    apps.report_window("w-home", "launcher")
    assert apps.previous_app == "false"  # the home screen alone


def test_the_home_screen_over_an_app():
    apps = KwinApps()
    home_over(apps)
    assert apps.previous_app == "true"
    assert apps.previous_window() == "w-kodi"


def test_only_while_the_home_screen_is_in_front():
    apps = KwinApps()
    apps.report_window("w-kodi", "app")
    assert apps.previous_app == "false"
    home_over(apps)
    apps.report_window("w-overlay", "other")  # the home screen's sidebar, or an overlay
    assert apps.previous_app == "false"
    apps.report_window("", "")  # nothing active
    assert apps.previous_app == "false"
    apps.report_window("w-home", "launcher")
    assert apps.previous_app == "true"
    assert apps.previous_window() == "w-kodi"  # an overlay is never the app to go back to


def test_the_last_app_is_the_one():
    apps = KwinApps()
    apps.report_window("w-kodi", "app")
    home_over(apps, "w-tube")
    assert apps.previous_window() == "w-tube"


def test_forgotten_when_its_window_closes():
    apps = KwinApps()
    home_over(apps)
    apps.window_closed("w-other")
    assert apps.previous_app == "true"
    apps.window_closed("w-kodi")
    assert apps.previous_app == "false"
    assert apps.previous_window() == ""


async def test_forgotten_on_lock_and_when_kwin_restarts():
    bus = FakeMessageBus()
    bus.replies["loadScript"] = reply(1)
    apps = KwinApps()
    await apps.watch(bus)
    assert [body[0] for member, body in bus.calls if member == "AddMatch"][1] == (
        "type='signal',interface='org.freedesktop.ScreenSaver',member='ActiveChanged'"
    )
    home_over(apps)
    bus.emit(signal("org.freedesktop.ScreenSaver", "ActiveChanged", False))  # unlocked: nothing
    assert apps.previous_app == "true"
    bus.emit(signal("org.freedesktop.ScreenSaver", "ActiveChanged", True))
    assert apps.previous_app == "false"
    home_over(apps)
    bus.emit(signal("org.freedesktop.DBus", "NameOwnerChanged", "org.kde.KWin", ":1.5", ""))
    assert apps.previous_app is None
    assert apps.previous_window() == ""
    await asyncio.sleep(0)


def test_focus_script_is_packaged_and_asks_for_the_window():
    text = Path(focus_script_path()).read_text()
    assert resources.files("bigscreen_remote").joinpath("kwin/focus-previous.js").is_file()
    for needle in (
        "org.bigscreen.Remote",
        "PreviousWindow",
        "internalId",
        "minimized = false",
        "activeWindow",
    ):
        assert needle in text
    report = Path(script_path()).read_text()
    needles = ("ReportActiveWindow", "ReportWindowClosed", "windowRemoved", "desktopWindow", "skipTaskbar")
    for needle in needles:
        assert needle in report


async def test_focus_previous_loads_the_one_shot_script():
    bus = FakeMessageBus()
    bus.replies["loadScript"] = reply(4)
    apps = KwinApps()
    await apps.watch(bus)
    bus.calls.clear()
    home_over(apps)
    assert apps.focus_previous() is True
    await apps.wait()
    assert bus.calls == [
        ("unloadScript", (FOCUS_SCRIPT_NAME,)),
        ("loadScript", (focus_script_path(), FOCUS_SCRIPT_NAME)),
        ("start", ()),
    ]


async def test_focus_previous_without_a_bus_or_an_app_does_nothing():
    apps = KwinApps()
    home_over(apps)
    assert apps.focus_previous() is False  # no bus yet
    bus = FakeMessageBus()
    await apps.watch(bus)
    apps.window_closed("w-kodi")
    assert apps.focus_previous() is False
    await apps.wait()
    assert "loadScript" not in bus.members()


async def test_focus_previous_failure_is_logged(caplog):
    for answer in (error(), reply(-1), OSError("bus gone")):
        bus = FakeMessageBus()
        bus.replies["loadScript"] = answer
        apps = KwinApps()
        await apps.watch(bus)
        home_over(apps)
        with caplog.at_level(logging.WARNING):
            assert apps.focus_previous() is True
            await apps.wait()
        assert "start" not in bus.members()
    assert caplog.text.count("Cannot bring back the previous app") == 3
