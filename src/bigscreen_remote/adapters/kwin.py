"""The focused app, reported by a small KWin script, and the app to go back to from the home
screen."""

import asyncio
import logging
from importlib import resources

from dbus_next import Message, MessageType

log = logging.getLogger(__name__)

SCRIPT_NAME = "bigscreen-remote-active-app"
FOCUS_SCRIPT_NAME = "bigscreen-remote-focus-previous"
_KWIN = "org.kde.KWin"
_OWNER_CHANGED = (
    "type='signal',sender='org.freedesktop.DBus',interface='org.freedesktop.DBus',"
    f"member='NameOwnerChanged',arg0='{_KWIN}'"
)
_SCREENSAVER = "org.freedesktop.ScreenSaver"
_LOCKED = f"type='signal',interface='{_SCREENSAVER}',member='ActiveChanged'"
# What the KWin script says the active window is (see kwin/active-app.js).
APP, LAUNCHER = "app", "launcher"


def script_path() -> str:
    return str(resources.files("bigscreen_remote").joinpath("kwin/active-app.js"))


def focus_script_path() -> str:
    return str(resources.files("bigscreen_remote").joinpath("kwin/focus-previous.js"))


class KwinApps:
    """Holds the app ID the KWin script last reported; None while it is not known.

    It also keeps, in memory only, the window of the last app that was in front: an ordinary
    application window, never the home screen, an overlay or a panel. It is forgotten when that
    window closes, when the session is locked, when KWin restarts, and with the daemon."""

    def __init__(self) -> None:
        self.active_app: str | None = None
        self._tasks: set[asyncio.Task] = set()
        self._bus = None
        self._known = False  # whether KWin has reported a window since it (re)started
        self._home = False  # whether the home screen is the active window
        self._last_app = ""  # KWin's internal ID of the last app window that was active

    def report(self, app_id: str) -> None:
        self.active_app = app_id or None

    def report_window(self, window_id: str, kind: str) -> None:
        """The active window is now `window_id`, of `kind` "app", "launcher" or anything else
        (an overlay, a panel, or "" for none)."""
        self._known = True
        self._home = kind == LAUNCHER
        if kind == APP and window_id:
            self._last_app = window_id

    def window_closed(self, window_id: str) -> None:
        if window_id == self._last_app:
            self._last_app = ""

    def forget(self) -> None:
        self._last_app = ""

    @property
    def previous_app(self) -> str | None:
        """The built-in state `previous_app`: "true" while the home screen is in front and the
        app that was in front before it is still open."""
        if not self._known:
            return None
        return "true" if self._home and self._last_app else "false"

    def previous_window(self) -> str:
        """For the focus script: the window to bring back, or "" for none."""
        return self._last_app

    def focus_previous(self) -> bool:
        """Have KWin bring back the last app. Returns at once; False if there is none or no bus."""
        if self._bus is None or not self._last_app:
            return False
        self._spawn(self._focus(self._bus))
        return True

    async def _focus(self, bus) -> None:
        try:
            await self._scripting(bus, "unloadScript", "s", [FOCUS_SCRIPT_NAME])
            loaded = await self._scripting(bus, "loadScript", "ss", [focus_script_path(), FOCUS_SCRIPT_NAME])
            if loaded.message_type == MessageType.ERROR:
                raise RuntimeError(loaded.error_name)
            if loaded.body[0] < 0:
                raise RuntimeError("KWin refused the script")
            await self._scripting(bus, "start", "", [])
        except Exception as error:
            log.warning("Cannot bring back the previous app: %s", error)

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
        """Load the script again whenever KWin restarts, and forget the last app when the
        session is locked."""
        self._bus = bus

        def on_signal(message) -> None:
            if message.message_type != MessageType.SIGNAL:
                return
            if message.interface == _SCREENSAVER and message.member == "ActiveChanged":
                if message.body[0] is True:
                    self.forget()
                return
            if message.member != "NameOwnerChanged":
                return
            if message.interface != "org.freedesktop.DBus" or message.body[0] != _KWIN:
                return
            self.active_app = None
            self._known = self._home = False
            self.forget()
            if message.body[2]:
                self._spawn(self.load(bus))

        for rule in (_OWNER_CHANGED, _LOCKED):
            await bus.call(
                Message(
                    destination="org.freedesktop.DBus",
                    path="/org/freedesktop/DBus",
                    interface="org.freedesktop.DBus",
                    member="AddMatch",
                    signature="s",
                    body=[rule],
                )
            )
        bus.add_message_handler(on_signal)

    async def wait(self) -> None:
        await asyncio.gather(*list(self._tasks), return_exceptions=True)

    def _spawn(self, coroutine) -> None:
        task = asyncio.ensure_future(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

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
