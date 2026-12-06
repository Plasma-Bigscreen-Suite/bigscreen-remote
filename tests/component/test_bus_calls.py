"""The dbus action's adapter against a stand-in session bus with a stand-in Glance on it."""

import asyncio
import logging

from dbus_next import MessageFlag, MessageType

from bigscreen_remote.actions import ActionRunner, parse_action
from bigscreen_remote.adapters.bus_calls import SessionCalls
from tests.fake_dbus import FakeMessageBus, FakePeer, error
from tests.fakes import FakeRunner, FakeSink, FakeTv

GLANCE = ("org.bigscreen.Glance", "/org/bigscreen/Glance", "org.bigscreen.Glance", "Execute")


def glance_bus():
    bus = FakeMessageBus()
    peer = FakePeer(bus, "org.bigscreen.Glance", "/org/bigscreen/Glance", State="idle")
    peer.method("Execute")
    return bus, peer


def call(calls, *args, signature="s", timeout_s=1.0):
    return calls.call(*GLANCE, signature, list(args), timeout_s=timeout_s, owner="info")


async def test_nothing_is_called_until_a_bus_is_attached():
    calls = SessionCalls()
    assert call(calls, "x") is False
    bus, peer = glance_bus()
    calls.attach(bus)
    assert call(calls, "x") is True
    await calls.wait()
    assert peer.executed == [("Execute", ("x",))]


async def test_the_call_is_sent_as_written(caplog):
    bus, _ = glance_bus()
    calls = SessionCalls()
    calls.attach(bus)
    with caplog.at_level(logging.DEBUG, logger="bigscreen_remote.adapters.bus_calls"):
        call(calls, "a", 2, 2**40, 0.5, True, signature="sixdb")
        await calls.wait()
    (message,) = bus.messages
    assert message.message_type == MessageType.METHOD_CALL
    assert (message.destination, message.path, message.interface, message.member) == GLANCE
    assert message.signature == "sixdb"
    assert message.body == ["a", 2, 2**40, 0.5, True]
    assert "Button info: org.bigscreen.Glance.Execute on org.bigscreen.Glance answered" in caplog.text


async def test_a_press_runs_the_action_end_to_end_with_a_fresh_id():
    bus, peer = glance_bus()
    calls = SessionCalls()
    calls.attach(bus)
    runner = ActionRunner(sink=FakeSink(), tv=FakeTv(), commands=FakeRunner(), bus=calls)
    spec = parse_action(
        {
            "dbus": {
                "service": GLANCE[0],
                "path": GLANCE[1],
                "interface": GLANCE[2],
                "method": GLANCE[3],
                "args": ['{"id": "{id}", "command": "expand"}'],
            }
        },
        "p",
    )
    runner.run(spec, owner="info")
    runner.run(spec, owner="info")
    await calls.wait()
    first, second = (body[0] for _, body in peer.executed)
    assert first.startswith('{"id": "') and first.endswith('", "command": "expand"}')
    assert first != second


async def test_a_service_that_is_not_running_is_one_line_in_the_log(caplog):
    bus, peer = glance_bus()
    peer.stop()
    calls = SessionCalls()
    calls.attach(bus)
    with caplog.at_level(logging.WARNING):
        assert call(calls, "x") is True
        await calls.wait()
    assert peer.executed == []
    assert caplog.messages == [
        "Button info: org.bigscreen.Glance.Execute on org.bigscreen.Glance refused: "
        "org.freedesktop.DBus.Error.ServiceUnknown"
    ]


async def test_an_error_answer_is_logged(caplog):
    bus, peer = glance_bus()
    peer.answer = error("org.freedesktop.DBus.Error.InvalidArgs")
    calls = SessionCalls()
    calls.attach(bus)
    with caplog.at_level(logging.WARNING):
        call(calls, "x")
        await calls.wait()
    assert "refused: org.freedesktop.DBus.Error.InvalidArgs" in caplog.text


async def test_a_call_that_cannot_be_made_is_logged(caplog):
    bus, _ = glance_bus()
    bus.replies["Execute"] = OSError("connection lost")
    calls = SessionCalls()
    calls.attach(bus)
    with caplog.at_level(logging.WARNING):
        call(calls, "x")
        await calls.wait()
    assert (
        "Button info: cannot call org.bigscreen.Glance.Execute on org.bigscreen.Glance: connection lost"
        in (caplog.text)
    )


class SlowBus(FakeMessageBus):
    def __init__(self):
        super().__init__()
        self.never = asyncio.Event()

    async def call(self, message):
        self.messages.append(message)
        await self.never.wait()


async def test_no_answer_in_time_is_logged_and_not_waited_for_again(caplog):
    bus = SlowBus()
    calls = SessionCalls()
    calls.attach(bus)
    with caplog.at_level(logging.WARNING):
        call(calls, "x", timeout_s=0.01)
        await calls.wait()
    assert (
        "Button info: no answer from org.bigscreen.Glance.Execute on org.bigscreen.Glance within 0.01 s"
        in (caplog.text)
    )
    assert len(bus.messages) == 1


async def test_close_cancels_the_calls_still_waiting():
    bus = SlowBus()
    calls = SessionCalls()
    calls.attach(bus)
    call(calls, "x", timeout_s=60)
    await asyncio.sleep(0)
    await calls.close()
    assert calls._tasks == set()


async def test_a_quiet_call_starts_no_service_and_its_failure_is_not_a_warning(caplog):
    bus, peer = glance_bus()
    peer.stop()
    calls = SessionCalls()
    calls.attach(bus)
    with caplog.at_level(logging.INFO):
        calls.call(*GLANCE, "s", ["x"], timeout_s=1.0, owner="voice", quiet=True)
        call(calls, "y")
        await calls.wait()
    quiet, loud = bus.messages
    assert quiet.flags == MessageFlag.NO_AUTOSTART
    assert loud.flags == MessageFlag.NONE
    levels = [(record.levelname, record.getMessage()) for record in caplog.records]
    assert levels == [
        (
            "INFO",
            "Button voice: org.bigscreen.Glance.Execute on org.bigscreen.Glance refused: "
            "org.freedesktop.DBus.Error.ServiceUnknown",
        ),
        (
            "WARNING",
            "Button info: org.bigscreen.Glance.Execute on org.bigscreen.Glance refused: "
            "org.freedesktop.DBus.Error.ServiceUnknown",
        ),
    ]
