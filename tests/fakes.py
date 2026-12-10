"""Fakes for the daemon's ports, so the logic runs without hardware."""

import heapq
import itertools
from collections.abc import Callable, Sequence

from bigscreen_remote.ports import InputEvent, VolumeStep


class FakeHandle:
    def __init__(self) -> None:
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class FakeClock:
    """A clock that only moves when the test says so."""

    def __init__(self) -> None:
        self.time = 0.0
        self._queue: list[tuple[float, int, FakeHandle, Callable[[], None]]] = []
        self._order = itertools.count()

    def now(self) -> float:
        return self.time

    def call_later(self, delay: float, fn: Callable[[], None]) -> FakeHandle:
        handle = FakeHandle()
        heapq.heappush(self._queue, (self.time + delay, next(self._order), handle, fn))
        return handle

    def advance(self, seconds: float) -> None:
        """Move time on, running every callback that comes due, in time order."""
        end = self.time + seconds
        while self._queue and self._queue[0][0] <= end + 1e-9:
            due, _, handle, fn = heapq.heappop(self._queue)
            self.time = max(self.time, due)
            if not handle.cancelled:
                fn()
        self.time = end

    @property
    def pending(self) -> int:
        return sum(1 for _, _, handle, _ in self._queue if not handle.cancelled)


class FakeSink:
    def __init__(self) -> None:
        self.events: list[object] = []
        self.fail_next: Exception | None = None

    def write(self, event: InputEvent) -> None:
        if self.fail_next is not None:
            error, self.fail_next = self.fail_next, None
            raise error
        self.events.append(event)

    def press(self, code: int) -> None:
        self.events.append(("press", code))

    def release(self, code: int) -> None:
        self.events.append(("release", code))


class FakeTv:
    def __init__(self) -> None:
        self.gate_result = False
        self.gate_calls = 0
        self.gate_error: Exception | None = None
        self.volumes: list[VolumeStep] = []
        self.sent: list[str] = []
        self.send_error: Exception | None = None

    def gate(self) -> bool:
        self.gate_calls += 1
        if self.gate_error is not None:
            raise self.gate_error
        return self.gate_result

    def volume(self, step: VolumeStep) -> None:
        self.volumes.append(step)

    def send(self, command: str) -> None:
        if self.send_error is not None:
            raise self.send_error
        self.sent.append(command)


class FakeApps:
    def __init__(self, active_app: str | None = None, previous_app: str | None = None) -> None:
        self.active_app = active_app
        self.previous_app = previous_app


class FakeRunner:
    def __init__(self) -> None:
        self.started: list[tuple[tuple[str, ...], float, str]] = []
        self.busy = False

    def start(self, argv: Sequence[str], *, timeout_s: float, owner: str) -> bool:
        if self.busy:
            return False
        self.started.append((tuple(argv), timeout_s, owner))
        return True


class FakeBus:
    def __init__(self, connected: bool = True) -> None:
        self.connected = connected
        self.sent: list[str] = []

    def send(self, command: str) -> None:
        self.sent.append(command)


class FakeActions:
    """Records the specs a router asks to run."""

    def __init__(self) -> None:
        self.ran: list[tuple[object, str]] = []
        self.quiet: list[object] = []  # the specs run quietly (a release)

    def run(self, spec: object, *, owner: str, quiet: bool = False) -> None:
        self.ran.append((spec, owner))
        if quiet:
            self.quiet.append(spec)


class FakeBusCaller:
    """Records the D-Bus calls an action asks for."""

    def __init__(self, connected: bool = True) -> None:
        self.connected = connected
        self.calls: list[tuple] = []
        self.quiet: list[bool] = []

    def call(
        self, service, path, interface, method, signature, args, *, timeout_s, owner, quiet=False
    ) -> bool:
        if not self.connected:
            return False
        self.calls.append((service, path, interface, method, signature, list(args), timeout_s, owner))
        self.quiet.append(quiet)
        return True


class FakeStates:
    """The states of the config, with the values a test gives them."""

    def __init__(self, **values: str) -> None:
        self.values: dict[str, str] = dict(values)
        self.error: Exception | None = None

    def value(self, name: str) -> str | None:
        if self.error is not None:
            raise self.error
        return self.values.get(name)
