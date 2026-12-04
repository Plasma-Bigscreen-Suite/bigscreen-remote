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


class CecBus(Protocol):
    connected: bool

    def send(self, command: str) -> None: ...


class CommandRunner(Protocol):
    def start(self, argv: Sequence[str], *, timeout_s: float, owner: str) -> bool:
        """Start a command without waiting for it. False if it was not started."""


class TvPort(Protocol):
    def gate(self) -> bool:
        """Called for every key press. True if the press must be swallowed, because it wakes the
        TV or brings it back to this PC's input."""

    def volume(self, step: VolumeStep) -> None: ...

    def send(self, command: str) -> None: ...
