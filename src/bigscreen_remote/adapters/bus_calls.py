"""Method calls on the session bus, for the `dbus` action of a button."""

import asyncio
import logging
from collections.abc import Sequence

from dbus_next import Message, MessageFlag, MessageType

log = logging.getLogger(__name__)


class SessionCalls:
    """Makes calls without waiting for them. A call that fails, is refused or takes too long is
    logged; nothing is raised and nothing is tried again.

    The session bus is opened after the buttons are set up, and may never come: until `attach`
    is given one, no call is made."""

    def __init__(self) -> None:
        self._bus = None
        self._tasks: set[asyncio.Task] = set()

    def attach(self, bus) -> None:
        self._bus = bus

    def call(
        self,
        service: str,
        path: str,
        interface: str,
        method: str,
        signature: str,
        args: Sequence[object],
        *,
        timeout_s: float,
        owner: str,
        quiet: bool = False,
    ) -> bool:
        if self._bus is None:
            return False
        task = asyncio.ensure_future(
            self._call(
                self._bus, (service, path, interface, method), signature, list(args), timeout_s, owner, quiet
            )
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return True

    @staticmethod
    async def _call(
        bus, target: tuple[str, str, str, str], signature: str, body: list, timeout_s, owner, quiet=False
    ):
        service, path, interface, method = target
        what = f"{interface}.{method} on {service}"
        # A quiet call only finishes what an earlier one began: it never starts the service.
        report = log.info if quiet else log.warning
        try:
            message = Message(
                destination=service,
                path=path,
                interface=interface,
                member=method,
                signature=signature,
                body=body,
                flags=MessageFlag.NO_AUTOSTART if quiet else MessageFlag.NONE,
            )
            answer = await asyncio.wait_for(bus.call(message), timeout_s)
        except TimeoutError:
            report("Button %s: no answer from %s within %g s", owner, what, timeout_s)
            return
        except Exception as error:
            report("Button %s: cannot call %s: %s", owner, what, error)
            return
        if answer.message_type == MessageType.ERROR:
            # Also what the bus answers when nothing owns the name: the service is not running.
            report("Button %s: %s refused: %s", owner, what, answer.error_name)
        else:
            log.debug("Button %s: %s answered %s", owner, what, answer.body)

    async def wait(self) -> None:
        await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def close(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await self.wait()
