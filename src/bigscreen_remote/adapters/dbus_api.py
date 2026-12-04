"""The daemon's D-Bus service on the session bus, for Home Assistant bridges and scripts.

It offers CEC and the TV's state. Nothing here runs a command or takes a file path."""

from collections.abc import Callable
from typing import Any

from dbus_next import DBusError
from dbus_next.constants import NameFlag, PropertyAccess, RequestNameReply
from dbus_next.service import ServiceInterface, dbus_property, method

from ..cec.frames import Frame, FrameError
from ..cec.tv import Tv
from ..ports import VolumeStep
from .kwin import KwinApps

NAME = "org.bigscreen.Remote"
PATH = "/org/bigscreen/Remote"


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


async def serve(bus, interface: RemoteInterface) -> None:
    bus.export(PATH, interface)
    if await bus.request_name(NAME, NameFlag.DO_NOT_QUEUE) != RequestNameReply.PRIMARY_OWNER:
        raise NameTaken(f"{NAME} is taken on the session bus: bigscreen-remote is already running")
