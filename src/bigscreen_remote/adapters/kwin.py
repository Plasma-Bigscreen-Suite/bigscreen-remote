"""The focused app, reported by a small KWin script."""

import asyncio
import logging
from importlib import resources

from dbus_next import Message, MessageType

log = logging.getLogger(__name__)

SCRIPT_NAME = "bigscreen-remote-active-app"
_KWIN = "org.kde.KWin"
_OWNER_CHANGED = (
    "type='signal',sender='org.freedesktop.DBus',interface='org.freedesktop.DBus',"
    f"member='NameOwnerChanged',arg0='{_KWIN}'"
)


def script_path() -> str:
    return str(resources.files("bigscreen_remote").joinpath("kwin/active-app.js"))


class KwinApps:
    """Holds the app ID the KWin script last reported; None while it is not known."""

    def __init__(self) -> None:
        self.active_app: str | None = None
        self._tasks: set[asyncio.Task] = set()

    def report(self, app_id: str) -> None:
        self.active_app = app_id or None

    async def load(self, bus) -> bool:
        """(Re)load the script into KWin. False, with a log line, if KWin will not take it."""
        try:
            await self._scripting(bus, "unloadScript", "s", [SCRIPT_NAME])
            # Qt exposes overloaded loadScript methods; the signature picks the two-string one.
            loaded = await self._scripting(bus, "loadScript", "ss", [script_path(), SCRIPT_NAME])
            if loaded.message_type == MessageType.ERROR:
                raise RuntimeError(loaded.error_name)
            if loaded.body[0] < 0:
                raise RuntimeError("KWin refused the script")
            # start() runs every loaded script that is not running yet. A script's own
            # /Scripting/ScriptN path is not safe to call: KWin reuses the numbers.
            await self._scripting(bus, "start", "", [])
        except Exception as error:
            log.warning("Cannot load the KWin script; per-app bindings fall back to defaults: %s", error)
            return False
        return True

    async def watch(self, bus) -> None:
        """Load the script again whenever KWin restarts."""

        def owner_changed(message) -> None:
            if message.message_type != MessageType.SIGNAL or message.member != "NameOwnerChanged":
                return
            if message.interface != "org.freedesktop.DBus" or message.body[0] != _KWIN:
                return
            self.active_app = None
            if message.body[2]:
                task = asyncio.ensure_future(self.load(bus))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)

        await bus.call(
            Message(
                destination="org.freedesktop.DBus",
                path="/org/freedesktop/DBus",
                interface="org.freedesktop.DBus",
                member="AddMatch",
                signature="s",
                body=[_OWNER_CHANGED],
            )
        )
        bus.add_message_handler(owner_changed)

    @staticmethod
    async def _scripting(bus, member: str, signature: str, body: list):
        return await bus.call(
            Message(
                destination=_KWIN,
                path="/Scripting",
                interface="org.kde.kwin.Scripting",
                member=member,
                signature=signature,
                body=body,
            )
        )
