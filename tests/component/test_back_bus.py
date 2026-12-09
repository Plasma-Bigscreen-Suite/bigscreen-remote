"""Back's routing against a private bus with stand-ins for Assist and Glance.

The bus knows one service file, for org.bigscreen.Assist, whose program only records that it was
started (tests/fixtures/started_stub.py): following a state must never start it. The stand-ins
that do answer are served from this process. Skipped where there is no dbus-daemon; in CI that is
a failure instead."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from dbus_next import Message
from dbus_next.aio import MessageBus
from dbus_next.service import PropertyAccess, ServiceInterface, dbus_property, method

from bigscreen_remote import back, keycodes
from bigscreen_remote.actions import ActionRunner
from bigscreen_remote.adapters.bus_calls import SessionCalls
from bigscreen_remote.adapters.states import BusStates
from bigscreen_remote.config import parse
from bigscreen_remote.ports import InputEvent
from bigscreen_remote.router import Router
from bigscreen_remote.tomlwriter import dumps
from tests.fakes import FakeApps, FakeClock, FakeRunner, FakeSink, FakeTv

DAEMON = shutil.which("dbus-daemon")
pytestmark = pytest.mark.skipif(DAEMON is None and not os.environ.get("CI"), reason="needs dbus-daemon")
STUB = Path(__file__).parents[1] / "fixtures" / "started_stub.py"
ASSIST, GLANCE = "org.bigscreen.Assist", "org.bigscreen.Glance"
BACK = keycodes.code("KEY_BACK")

BUS_CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:path={socket}</listen>
  <auth>EXTERNAL</auth>
  <servicedir>{services}</servicedir>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


@pytest.fixture
def private_bus():
    assert DAEMON, "dbus-daemon is missing; ci.yml installs it with apt-packages"
    folder = Path(tempfile.mkdtemp(prefix="bsr-back-"))
    services = folder / "services"
    services.mkdir()
    record = folder / "started"
    (services / f"{ASSIST}.service").write_text(
        f"[D-BUS Service]\nName={ASSIST}\nExec={sys.executable} -I {STUB} {ASSIST} {record}\n"
    )
    config = folder / "bus.conf"
    config.write_text(BUS_CONFIG.format(socket=folder / "bus", services=services))
    daemon = subprocess.Popen(
        [DAEMON, f"--config-file={config}", "--nofork", "--print-address=1"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        line = daemon.stdout.readline().strip()
        assert line.startswith("unix:path="), line
        yield line, record
    finally:
        daemon.terminate()
        daemon.wait(timeout=5)
        shutil.rmtree(folder, ignore_errors=True)


class Assist(ServiceInterface):
    def __init__(self, presented):
        super().__init__(ASSIST)
        self.presented = presented
        self.requests: list[dict] = []

    @method()
    def Execute(self, request: "s") -> "s":  # noqa: F821
        self.requests.append(json.loads(request))
        return json.dumps({"id": self.requests[-1]["id"], "ok": True, "result": {"action": "collapsed"}})

    @dbus_property(access=PropertyAccess.READ)
    def Presented(self) -> "b":  # noqa: F821
        return self.presented

    def show(self, presented):
        self.presented = presented
        self.emit_properties_changed({"Presented": presented})


class Glance(ServiceInterface):
    def __init__(self, state):
        super().__init__(GLANCE)
        self.state = state

    @dbus_property(access=PropertyAccess.READ)
    def State(self) -> "s":  # noqa: F821
        return self.state

    def show(self, state):
        self.state = state
        self.emit_properties_changed({"State": state})


async def until(condition, timeout_s=5.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while not condition():
        assert loop.time() < deadline, "timed out"
        await asyncio.sleep(0.01)


async def owned(bus, name) -> bool:
    answer = await bus.call(
        Message(
            destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus",
            member="NameHasOwner",
            signature="s",
            body=[name],
        )
    )
    return answer.body[0]


class Rig:
    def __init__(self, bus):
        config = parse(
            dumps(
                {"state": back.STATES, "buttons": {"back": {"key": back.KEY, "when": back.ENTRIES}}},
                inline_depth=4,
            )
        )
        self.calls = SessionCalls()
        self.calls.attach(bus)
        self.states = BusStates(config.states, read_timeout_s=2.0)
        self.states.watch(bus)
        self.sink = FakeSink()
        self.router = Router(
            config,
            sink=self.sink,
            tv=FakeTv(),
            apps=FakeApps(previous_app="false"),
            actions=ActionRunner(sink=FakeSink(), tv=FakeTv(), commands=FakeRunner(), bus=self.calls),
            clock=FakeClock(),
            states=self.states,
        )

    async def back(self):
        for value in (1, 0):
            self.router.handle(InputEvent("kbd", keycodes.EV_KEY, BACK, value))
        await self.calls.wait()

    @property
    def forwarded(self):
        return [event.value for event in self.sink.events if getattr(event, "code", None) == BACK]


async def serve(address, name, path, interface):
    bus = await MessageBus(bus_address=address).connect()
    bus.export(path, interface)
    await bus.request_name(name)
    return bus


async def test_following_assist_never_starts_it_and_back_stays_the_key(private_bus):
    address, record = private_bus
    bus = await MessageBus(bus_address=address).connect()
    rig = Rig(bus)
    await rig.states.wait()
    assert rig.states.value("assist_presented") is None
    await rig.back()
    assert rig.forwarded == [1, 0]
    assert not record.exists()
    assert not await owned(bus, ASSIST)
    await rig.states.close()
    bus.disconnect()


async def test_presented_flips_and_the_next_back_follows(private_bus):
    address, record = private_bus
    assist = Assist(False)
    assist_bus = await serve(address, ASSIST, "/org/bigscreen/Assist", assist)
    glance = Glance("idle")
    glance_bus = await serve(address, GLANCE, "/org/bigscreen/Glance", glance)
    bus = await MessageBus(bus_address=address).connect()
    rig = Rig(bus)
    await until(lambda: rig.states.value("assist_presented") == "false")
    await rig.back()
    assert rig.forwarded == [1, 0] and assist.requests == []

    assist.show(True)
    await until(lambda: rig.states.value("assist_presented") == "true")
    await rig.back()
    assert [request["command"] for request in assist.requests] == ["back"]
    assert rig.forwarded == [1, 0]

    glance.show("interactive")  # Glance's card has the keyboard: it comes first
    await until(lambda: rig.states.value("glance") == "interactive")
    await rig.back()
    assert rig.forwarded == [1, 0, 1, 0] and len(assist.requests) == 1

    glance.show("passive")
    assist.show(False)
    await until(lambda: rig.states.value("assist_presented") == "false")
    await until(lambda: rig.states.value("glance") == "passive")
    await rig.back()
    assert rig.forwarded == [1, 0, 1, 0, 1, 0] and len(assist.requests) == 1

    assist_bus.disconnect()  # gone: the state is unknown, and Back the key
    await until(lambda: rig.states.value("assist_presented") is None)
    await rig.back()
    assert len(rig.forwarded) == 8
    assert not record.exists()
    await rig.states.close()
    for one in (bus, glance_bus):
        one.disconnect()
