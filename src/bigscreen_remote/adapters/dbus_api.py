"""The daemon's D-Bus service on the session bus.

`org.bigscreen.Remote` offers CEC and the TV's state, for Home Assistant bridges and scripts.
`org.bigscreen.Remote.Settings` is for the settings app: it reads and changes the buttons.
`org.bigscreen.Remote.Navigation` presses one of seven fixed keys, for a phone remote (Couchloom
Cast). None takes a file path; what a button runs is set through the second one."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

from dbus_next import DBusError
from dbus_next.constants import NameFlag, PropertyAccess, RequestNameReply
from dbus_next.service import ServiceInterface, dbus_property, method

from .. import keycodes
from ..cec.frames import Frame, FrameError
from ..cec.tv import Tv
from ..ports import VolumeStep
from .kwin import KwinApps

NAME = "org.bigscreen.Remote"
PATH = "/org/bigscreen/Remote"
SETTINGS_NAME = f"{NAME}.Settings"
NAVIGATION_NAME = f"{NAME}.Navigation"
# The only keys Navigation presses, as the TV's own remote's arrows, Select, Exit and Root Menu
# are pressed over CEC (config.py, _default_navigation). Nothing else can be asked for.
NAVIGATION_KEYS = {
    "up": "KEY_UP",
    "down": "KEY_DOWN",
    "left": "KEY_LEFT",
    "right": "KEY_RIGHT",
    "ok": "KEY_ENTER",
    "back": "KEY_BACK",
    "home": "KEY_HOMEPAGE",
}
CAPTURE_MIN_S, CAPTURE_MAX_S = 0.1, 30.0


class NameTaken(RuntimeError):
    """Another process owns the daemon's bus name."""


class RemoteInterface(ServiceInterface):
    def __init__(self, tv: Tv, apps: KwinApps, reload: Callable[[], str]) -> None:
        super().__init__(NAME)
        self.tv = tv
        self.apps = apps
        self.reload = reload
        self._reported = self._state()

    @method()
    def PowerOn(self):
        self.tv.power_on()

    @method()
    def Standby(self):
        self.tv.standby()

    @method()
    def MakeActiveSource(self):
        self.tv.make_active_source()

    @method()
    def VolumeUp(self):
        self.tv.volume(VolumeStep.UP)

    @method()
    def VolumeDown(self):
        self.tv.volume(VolumeStep.DOWN)

    @method()
    def Mute(self):
        self.tv.volume(VolumeStep.MUTE)

    @method()
    def SendCec(self, frame: "s"):
        try:
            encoded = Frame.parse(frame).encode()
        except FrameError as error:
            raise DBusError(f"{NAME}.Error.InvalidFrame", str(error)) from None
        self.tv.send(f"tx {encoded}")

    @method()
    def ReportActiveApp(self, app_id: "s"):
        self.apps.report(app_id)
        self.notify()

    @method()
    def ReportActiveWindow(self, window_id: "s", kind: "s"):
        self.apps.report_window(window_id, kind)

    @method()
    def ReportWindowClosed(self, window_id: "s"):
        self.apps.window_closed(window_id)

    @method()
    def PreviousWindow(self) -> "s":
        return self.apps.previous_window()

    @method()
    def Reload(self) -> "s":
        return self.reload()

    @dbus_property(access=PropertyAccess.READ)
    def TvPower(self) -> "s":
        return self.tv.power.value

    @dbus_property(access=PropertyAccess.READ)
    def ActiveSource(self) -> "s":
        return self.tv.source.value

    @dbus_property(access=PropertyAccess.READ)
    def CecConnected(self) -> "b":
        return self.tv.connected

    @dbus_property(access=PropertyAccess.READ)
    def ActiveApp(self) -> "s":
        return self.apps.active_app or ""

    @dbus_property(access=PropertyAccess.READ)
    def VolumeTarget(self) -> "s":
        """Where volume steps go: `tv`, `audio` or `auto` (the config's cec.volume_target)."""
        return self.tv.cec.volume_target

    def notify(self) -> None:
        """Tell listeners which properties changed since the last call."""
        state = self._state()
        changed = {name: value for name, value in state.items() if self._reported[name] != value}
        self._reported = state
        if changed:
            self.emit_properties_changed(changed)

    def _state(self) -> dict[str, Any]:
        return {
            "TvPower": self.tv.power.value,
            "ActiveSource": self.tv.source.value,
            "CecConnected": self.tv.connected,
            "ActiveApp": self.apps.active_app or "",
        }


class NavigationInterface(ServiceInterface):
    """Presses and releases one key of a closed list on the action keyboard, the way a button
    of the TV's own remote arrives over CEC. No other key, no text, no raw CEC."""

    def __init__(self, key: Callable[[int, bool], None]) -> None:
        super().__init__(NAVIGATION_NAME)
        self.key = key

    @method()
    def Press(self, key: "s"):
        name = NAVIGATION_KEYS.get(key)
        if name is None:
            known = ", ".join(NAVIGATION_KEYS)
            raise DBusError(f"{NAME}.Error.InvalidKey", f"The key must be one of {known}")
        code = keycodes.code(name)
        self.key(code, True)
        self.key(code, False)

    @dbus_property(access=PropertyAccess.READ)
    def Keys(self) -> "as":  # noqa: F722 (a D-Bus signature, not a Python name)
        return list(NAVIGATION_KEYS)


def capture_timeout(asked: float) -> float:
    return min(max(asked, CAPTURE_MIN_S), CAPTURE_MAX_S)


class SettingsInterface(ServiceInterface):
    """`settings` answers and applies; `router` lends the next key press."""

    def __init__(self, settings, router) -> None:
        super().__init__(SETTINGS_NAME)
        self.settings = settings
        self.router = router

    @method()
    def GetState(self) -> "s":
        return json.dumps(self.settings.state(), ensure_ascii=False)

    @method()
    def Apply(self, command: "s") -> "s":
        try:
            decoded = json.loads(command)
        except ValueError:
            return "command: is not JSON"
        return self.settings.apply(decoded)

    @method()
    async def CaptureKey(self, timeout_s: "d") -> "s":
        """The name of the next key pressed on the remote, which does nothing else; "" if none
        is pressed in time."""
        pressed: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        self.router.capture(lambda name: None if pressed.done() else pressed.set_result(name))
        try:
            return await asyncio.wait_for(pressed, capture_timeout(timeout_s))
        except TimeoutError:
            self.router.cancel_capture()
            return ""


async def serve(bus, interface: RemoteInterface, *more: ServiceInterface) -> None:
    for exported in (interface, *more):
        bus.export(PATH, exported)
    if await bus.request_name(NAME, NameFlag.DO_NOT_QUEUE) != RequestNameReply.PRIMARY_OWNER:
        raise NameTaken(f"{NAME} is taken on the session bus: bigscreen-remote is already running")
