"""The interfaces between the daemon's logic and the outside world.

The router and the TV model only know these, so they run against fakes in tests."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Protocol


@dataclass(frozen=True)
class InputEvent:
    """One evdev event, with the path of the device it came from."""

    device: str
    type: int
    code: int
    value: int


class VolumeStep(Enum):
    UP = "up"
    DOWN = "down"
    MUTE = "mute"


class Handle(Protocol):
    def cancel(self) -> None: ...


class Clock(Protocol):
    def now(self) -> float: ...

    def call_later(self, delay: float, fn: Callable[[], None]) -> Handle: ...


class KeySink(Protocol):
    def write(self, event: InputEvent) -> None:
        """Forward an event to the virtual copy of the device it came from."""

    def press(self, code: int) -> None:
        """Press a key on the action keyboard."""

    def release(self, code: int) -> None:
        """Release a key on the action keyboard."""


class AppTracker(Protocol):
    active_app: str | None
    # "true" while the home screen is in front and the app that was in front before it is still
    # open; "false" otherwise; None while KWin has not said.
    previous_app: str | None


class WindowPort(Protocol):
    def focus_previous(self) -> bool:
        """Start bringing back the app that was in front before the home screen. False if it
        could not be started."""


class CecBus(Protocol):
    connected: bool

    def send(self, command: str) -> None: ...


class CommandRunner(Protocol):
    def start(self, argv: Sequence[str], *, timeout_s: float, owner: str) -> bool:
        """Start a command without waiting for it. False if it was not started."""


class BusCaller(Protocol):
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
        """Start a method call on the session bus without waiting for its answer. False if it
        was not started, because there is no session bus. `quiet`: the call starts no service
        that is not running, and its failure is logged at info level only."""


class StateSource(Protocol):
    def value(self, name: str) -> str | None:
        """What the state called `name` in the config is now; None while it is not known."""


class TvPort(Protocol):
    def gate(self) -> bool:
        """Called for every key press. True if the press must be swallowed, because it wakes the
        TV or brings it back to this PC's input."""

    def volume(self, step: VolumeStep) -> None: ...

    def send(self, command: str) -> None: ...
