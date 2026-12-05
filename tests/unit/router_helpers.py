"""Shared setup for the router tests."""

from bigscreen_remote import keycodes
from bigscreen_remote.config import parse
from bigscreen_remote.ports import InputEvent
from bigscreen_remote.router import Router
from tests.fakes import FakeActions, FakeApps, FakeClock, FakeSink, FakeTv

K = keycodes.code
EV_KEY, EV_SYN, EV_REL, EV_MSC = keycodes.EV_KEY, keycodes.EV_SYN, keycodes.EV_REL, keycodes.EV_MSC


def key(name: str, value: int, device: str = "kbd") -> InputEvent:
    return InputEvent(device, EV_KEY, K(name), value)


def syn(device: str = "kbd") -> InputEvent:
    return InputEvent(device, EV_SYN, 0, 0)


class Rig:
    def __init__(self, text: str = "", states=None) -> None:
        self.sink = FakeSink()
        self.tv = FakeTv()
        self.apps = FakeApps()
        self.actions = FakeActions()
        self.clock = FakeClock()
        self.router = Router(
            parse(text),
            sink=self.sink,
            tv=self.tv,
            apps=self.apps,
            actions=self.actions,
            clock=self.clock,
            states=states,
        )

    def send(self, *events: InputEvent) -> None:
        for event in events:
            self.router.handle(event)

    def press(self, name: str, device: str = "kbd") -> None:
        self.send(key(name, 1, device))

    def repeat(self, name: str, device: str = "kbd") -> None:
        self.send(key(name, 2, device))

    def release(self, name: str, device: str = "kbd") -> None:
        self.send(key(name, 0, device))

    @property
    def ran(self) -> list[object]:
        return [spec for spec, _ in self.actions.ran]
