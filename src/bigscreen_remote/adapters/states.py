"""The states a button's `when` list tests: D-Bus properties on the session bus, kept up to date.

A button is decided the moment it is pressed, so the values are held here and never asked for at
that moment. A state is not known, and so matches nothing, while its service is not running,
while its property cannot be read, and until the first answer is in."""

import asyncio
import logging
from collections.abc import Mapping

from dbus_next import Message, MessageType
from dbus_next.constants import MessageFlag

from ..config import StateConfig

log = logging.getLogger(__name__)

_DBUS = "org.freedesktop.DBus"
_PROPERTIES = "org.freedesktop.DBus.Properties"
READ_TIMEOUT_S = 5.0


def _owner_rule(service: str) -> str:
    return f"type='signal',sender='{_DBUS}',interface='{_DBUS}',member='NameOwnerChanged',arg0='{service}'"


def _change_rule(state: StateConfig) -> str:
    return (
        f"type='signal',sender='{state.service}',path='{state.path}',interface='{_PROPERTIES}',"
        f"member='PropertiesChanged',arg0='{state.interface}'"
    )


def _text(value: object) -> str | None:
    """A property's value as a condition compares it. Only text, true/false and whole numbers
    can be compared."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str | int):
        return str(value)
    return None


class BusStates:
    def __init__(self, states: Mapping[str, StateConfig], *, read_timeout_s: float = READ_TIMEOUT_S) -> None:
        self.read_timeout_s = read_timeout_s
        self._states = dict(states)
        self._values: dict[str, str] = {}
        self._owners: dict[str, str] = {}  # service -> the unique name of the connection that owns it
        self._marks: dict[str, int] = {}  # counts a state's changes, so a late answer is not used
        self._rules: set[str] = set()
        self._bus = None
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()

    def value(self, name: str) -> str | None:
        return self._values.get(name)

    def set_states(self, states: Mapping[str, StateConfig]) -> None:
        """Follow these states from now on, after the config was loaded again."""
        if states == self._states:
            return
        self._states = dict(states)
        self._forget(list(self._values))
        self._owners.clear()
        if self._bus is not None:
            self._spawn(self._follow())

    def watch(self, bus) -> None:
        """Start following the states on `bus`. Returns at once; the values arrive later."""
        self._bus = bus
        bus.add_message_handler(self._on_message)
        self._spawn(self._follow())

    async def wait(self) -> None:
        """Until everything asked of the bus so far has been answered."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def close(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*list(self._tasks), return_exceptions=True)

    # What the bus is asked

    async def _follow(self) -> None:
        """Ask the bus for the signals of the states now wanted, then read each of them."""
        async with self._lock:
            states = dict(self._states)
            wanted = {_owner_rule(state.service) for state in states.values()}
            wanted |= {_change_rule(state) for state in states.values()}
            try:
                for rule in sorted(self._rules - wanted):
                    await self._bus_call("RemoveMatch", rule)
                    self._rules.discard(rule)
                for rule in sorted(wanted - self._rules):
                    await self._bus_call("AddMatch", rule)
                    self._rules.add(rule)
            except Exception as error:
                log.warning(
                    "Cannot follow the states of the config; their conditions may not apply: %s", error
                )
            for service in sorted({state.service for state in states.values()}):
                await self._find_owner(service)

    async def _find_owner(self, service: str) -> None:
        try:
            answer = await self._bus_call("GetNameOwner", service)
        except Exception as error:
            log.warning("Cannot ask who owns %s: %s", service, error)
            return
        # An error is the usual answer for a service that is not running.
        if answer.message_type != MessageType.ERROR:
            self._owned(service, answer.body[0])

    def _owned(self, service: str, owner: str) -> None:
        """`service` has this owner now; "" if it has none."""
        names = [name for name, state in self._states.items() if state.service == service]
        self._forget(names)
        if not owner:
            self._owners.pop(service, None)
            return
        self._owners[service] = owner
        for name in names:
            self._spawn(self._read(name))

    async def _read(self, name: str) -> None:
        state, mark = self._states.get(name), self._marks.get(name, 0)
        if state is None:  # the config was loaded again meanwhile, without this state
            return
        try:
            answer = await asyncio.wait_for(
                self._bus.call(
                    Message(
                        destination=state.service,
                        path=state.path,
                        interface=_PROPERTIES,
                        member="Get",
                        signature="ss",
                        body=[state.interface, state.property],
                        flags=MessageFlag.NO_AUTOSTART,  # reading a state never starts its service
                    )
                ),
                self.read_timeout_s,
            )
            if answer.message_type == MessageType.ERROR:
                raise RuntimeError(answer.error_name)
            value = _text(answer.body[0].value)
        except Exception as error:
            log.warning(
                "Cannot read the state %s; its conditions do not apply: %s", name, str(error) or "no answer"
            )
            return
        # Something newer than this answer may have come in while it was awaited.
        if self._marks.get(name, 0) == mark and self._states.get(name) == state:
            self._set(name, value)

    async def _bus_call(self, member: str, argument: str):
        return await asyncio.wait_for(
            self._bus.call(
                Message(
                    destination=_DBUS,
                    path="/org/freedesktop/DBus",
                    interface=_DBUS,
                    member=member,
                    signature="s",
                    body=[argument],
                )
            ),
            self.read_timeout_s,
        )

    # What the bus tells

    def _on_message(self, message) -> None:
        if message.message_type != MessageType.SIGNAL:
            return
        try:
            if message.interface == _DBUS and message.member == "NameOwnerChanged":
                service, _, new = message.body
                # Only the bus itself says who owns a name.
                if message.sender == _DBUS and any(
                    state.service == service for state in self._states.values()
                ):
                    self._owned(service, new)
            elif message.interface == _PROPERTIES and message.member == "PropertiesChanged":
                self._changed(message)
        except Exception:
            log.exception("A state signal could not be used")

    def _changed(self, message) -> None:
        interface, changed, invalidated = message.body
        for name, state in self._states.items():
            if (state.path, state.interface) != (message.path, interface):
                continue
            if self._owners.get(state.service) != message.sender:
                continue
            if state.property in changed:
                self._set(name, _text(changed[state.property].value))
            elif state.property in invalidated:
                self._forget([name])
                self._spawn(self._read(name))

    def _set(self, name: str, value: str | None) -> None:
        self._marks[name] = self._marks.get(name, 0) + 1
        if value is None:
            self._values.pop(name, None)
        else:
            self._values[name] = value
        log.debug("State %s is %s", name, "not known" if value is None else value)

    def _forget(self, names: list[str]) -> None:
        for name in names:
            self._set(name, None)

    def _spawn(self, coroutine) -> None:
        task = asyncio.ensure_future(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
