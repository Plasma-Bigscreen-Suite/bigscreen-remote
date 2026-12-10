"""Suspend and resume, from logind on the system bus.

A "delay" inhibitor holds the suspend back for a moment, long enough to tell the TV to go to
standby while the CEC adapter still has power."""

import asyncio
import contextlib
import logging
import os
from collections.abc import Awaitable, Callable

from dbus_next import Message, MessageType

log = logging.getLogger(__name__)

_LOGIN = "org.freedesktop.login1"
_LOGIN_PATH = "/org/freedesktop/login1"
_MANAGER = "org.freedesktop.login1.Manager"
_MATCH = f"type='signal',interface='{_MANAGER}',member='PrepareForSleep',path='{_LOGIN_PATH}'"
WHY = "Turn the TV off before the PC sleeps"


class SleepWatcher:
    def __init__(
        self,
        *,
        before: Callable[[], Awaitable[None]],
        after: Callable[[], Awaitable[None]],
        before_timeout_s: float = 4.0,
    ) -> None:
        self.before = before
        self.after = after
        self.before_timeout_s = before_timeout_s
        self._inhibitor: int | None = None

    async def run(self, bus) -> None:
        """Watch until cancelled. Returns at once, with a log line, if logind cannot be reached."""
        events: asyncio.Queue[bool] = asyncio.Queue()

        def on_message(message) -> None:
            if (
                message.message_type == MessageType.SIGNAL
                and message.interface == _MANAGER
                and message.member == "PrepareForSleep"
            ):
                events.put_nowait(bool(message.body[0]))

        try:
            await bus.call(
                Message(
                    destination="org.freedesktop.DBus",
                    path="/org/freedesktop/DBus",
                    interface="org.freedesktop.DBus",
                    member="AddMatch",
                    signature="s",
                    body=[_MATCH],
                )
            )
        except Exception as error:
            log.warning("Cannot watch for sleep; the TV will not follow the PC to standby: %s", error)
            return
        bus.add_message_handler(on_message)
        await self._inhibit(bus)
        recovery: asyncio.Task | None = None
        try:
            while True:
                going_to_sleep = await events.get()
                if recovery is not None:
                    recovery.cancel()
                    # Wait for it without taking its cancellation for one of this task's own:
                    # a shutdown that arrives meanwhile must still stop the watcher.
                    await asyncio.wait({recovery})
                    recovery = None
                if going_to_sleep:
                    try:
                        await asyncio.wait_for(self.before(), self.before_timeout_s)
                    except TimeoutError:
                        log.warning("Preparing for sleep took longer than %g s", self.before_timeout_s)
                    except Exception:
                        log.exception("Preparing for sleep failed")
                    finally:
                        self._release()
                else:
                    # Protect the next suspend before starting potentially slow CEC recovery.
                    await self._inhibit(bus)
                    recovery = asyncio.create_task(self._recover())
        finally:
            self._release()
            if recovery is not None:
                recovery.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await recovery

    async def _recover(self) -> None:
        try:
            await self.after()
        except Exception:
            log.exception("Recovering after resume failed")

    async def _inhibit(self, bus) -> None:
        self._release()
        try:
            reply = await bus.call(
                Message(
                    destination=_LOGIN,
                    path=_LOGIN_PATH,
                    interface=_MANAGER,
                    member="Inhibit",
                    signature="ssss",
                    body=["sleep", "bigscreen-remote", WHY, "delay"],
                )
            )
            if reply.message_type == MessageType.ERROR:
                raise RuntimeError(reply.error_name)
            self._inhibitor = reply.unix_fds[reply.body[0]]
        except Exception as error:
            log.warning("No sleep delay; the TV may not get its standby command in time: %s", error)

    def _release(self) -> None:
        if self._inhibitor is not None:
            os.close(self._inhibitor)
            self._inhibitor = None
