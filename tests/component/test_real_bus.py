"""The dbus action and the states of a `when` list against a real bus daemon and a real peer.

The other tests use a stand-in bus. These start a private dbus-daemon that knows no service
files and listens in a folder of its own, so nothing on the machine is reached or started.
Skipped where there is no dbus-daemon; in CI that is a failure instead."""

import asyncio
import json
import logging
import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

import pytest
from dbus_next import Message, Variant
from dbus_next.aio import MessageBus
from dbus_next.service import PropertyAccess, ServiceInterface, dbus_property, method

from bigscreen_remote import keycodes
from bigscreen_remote.actions import ActionRunner, parse_action
from bigscreen_remote.adapters.bus_calls import SessionCalls
from bigscreen_remote.adapters.states import BusStates
from bigscreen_remote.config import StateConfig, parse
from bigscreen_remote.ports import InputEvent
from bigscreen_remote.router import Router
from tests.fakes import FakeApps, FakeClock, FakeRunner, FakeSink, FakeTv

NAME = "org.bigscreen.RemoteTest"
PATH = "/org/bigscreen/RemoteTest"
DAEMON = shutil.which("dbus-daemon")
pytestmark = pytest.mark.skipif(DAEMON is None and not os.environ.get("CI"), reason="needs dbus-daemon")

BUS_CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:path={socket}</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


class Peer(ServiceInterface):
    def __init__(self, state="idle"):
        super().__init__(NAME)
        self.state = state
        self.requests: list[str] = []
        self.mixed: list[tuple] = []

    @method()
    def Execute(self, request: "s") -> "s":
        self.requests.append(request)
        return json.dumps({"id": json.loads(request)["id"], "ok": True, "result": {}})

    @method()
    def Mixed(self, text: "s", small: "i", large: "x", number: "d", flag: "b"):
        self.mixed.append((text, small, large, number, flag))

    @dbus_property(access=PropertyAccess.READ)
    def State(self) -> "s":
        return self.state

    @dbus_property(access=PropertyAccess.READ)
    def Protocol(self) -> "u":
        return 1

    def show(self, state):
        self.state = state
        self.emit_properties_changed({"State": state})


@pytest.fixture
def address():
    assert DAEMON, "dbus-daemon is missing; ci.yml installs it with apt-packages"
    folder = Path(tempfile.mkdtemp(prefix="bsr-bus-"))
    config = folder / "bus.conf"
    config.write_text(BUS_CONFIG.format(socket=folder / "bus"))
    daemon = subprocess.Popen(
        [DAEMON, f"--config-file={config}", "--nofork", "--print-address=1"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        line = daemon.stdout.readline().strip()
        assert line.startswith("unix:path="), line
        yield line
    finally:
        daemon.terminate()
        daemon.wait(timeout=5)
        shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
async def buses(address):
    """connect() gives a new connection to the private bus; all are closed afterwards."""
    opened = []

    async def connect():
        bus = await MessageBus(bus_address=address).connect()
        opened.append(bus)
        return bus

    yield connect
    for bus in opened:
        bus.disconnect()


async def serve(connect, peer):
    bus = await connect()
    bus.export(PATH, peer)
    await bus.request_name(NAME)
    return bus


async def until(condition, timeout_s=5.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while not condition():
        assert loop.time() < deadline, "timed out"
        await asyncio.sleep(0.01)


def action(method_name, args, name=NAME):
    call = {"service": name, "path": PATH, "interface": name, "method": method_name, "args": args}
    return parse_action({"dbus": call}, "p")


async def runner_on(connect):
    calls = SessionCalls()
    calls.attach(await connect())
    return calls, ActionRunner(sink=FakeSink(), tv=FakeTv(), commands=FakeRunner(), bus=calls)


def followed(**extra):
    return BusStates({"peer": StateConfig(NAME, PATH, NAME, "State"), **extra}, read_timeout_s=2.0)


async def test_a_press_calls_execute_on_a_real_service_with_a_new_id_each_time(buses):
    peer = Peer()
    await serve(buses, peer)
    calls, runner = await runner_on(buses)
    spec = action("Execute", ['{"id": "{id}", "command": "expand"}'])
    runner.run(spec, owner="info")
    runner.run(spec, owner="info")
    await calls.wait()
    requests = [json.loads(request) for request in peer.requests]
    assert [request["command"] for request in requests] == ["expand", "expand"]
    ids = [str(uuid.UUID(request["id"])) for request in requests]
    assert ids[0] != ids[1]


async def test_every_kind_of_argument_arrives_with_its_type(buses):
    peer = Peer()
    await serve(buses, peer)
    calls, runner = await runner_on(buses)
    runner.run(action("Mixed", ["a", -(2**31), 2**31, 0.5, True]), owner="info")
    await calls.wait()
    assert peer.mixed == [("a", -(2**31), 2**31, 0.5, True)]
    assert [type(value) for value in peer.mixed[0]] == [str, int, int, float, bool]


async def test_a_call_the_service_refuses_is_one_warning(buses, caplog):
    peer = Peer()
    await serve(buses, peer)
    calls, runner = await runner_on(buses)
    with caplog.at_level(logging.WARNING):
        runner.run(action("Mixed", ["a"]), owner="info")
        await calls.wait()
    records = [r for r in caplog.records if r.name == "bigscreen_remote.adapters.bus_calls"]
    assert len(records) == 1
    assert "refused: org.freedesktop.DBus.Error." in records[0].getMessage()
    assert peer.mixed == []


async def test_a_call_to_a_name_nobody_owns_is_one_warning(buses, caplog):
    calls, runner = await runner_on(buses)
    with caplog.at_level(logging.WARNING):
        runner.run(action("Execute", ["x"], name="org.bigscreen.RemoteTest.Absent"), owner="info")
        await calls.wait()
    records = [r for r in caplog.records if r.name == "bigscreen_remote.adapters.bus_calls"]
    assert len(records) == 1
    assert "refused: org.freedesktop.DBus.Error.ServiceUnknown" in records[0].getMessage()


async def test_a_state_is_read_followed_and_forgotten(buses):
    peer = Peer("idle")
    service_bus = await serve(buses, peer)
    states = followed(protocol=StateConfig(NAME, PATH, NAME, "Protocol"))
    states.watch(await buses())
    await states.wait()
    assert states.value("peer") == "idle"
    assert states.value("protocol") == "1"
    peer.show("passive")
    await until(lambda: states.value("peer") == "passive")
    service_bus.disconnect()
    await until(lambda: states.value("peer") is None)
    assert states.value("protocol") is None
    await serve(buses, Peer("fullscreen"))
    await until(lambda: states.value("peer") == "fullscreen")
    await states.close()


async def test_a_state_whose_service_is_not_running_is_unknown_until_it_starts(buses):
    states = followed()
    states.watch(await buses())
    await states.wait()
    assert states.value("peer") is None
    await serve(buses, Peer("passive"))
    await until(lambda: states.value("peer") == "passive")
    await states.close()


async def test_a_change_announced_by_another_program_is_not_believed(buses):
    peer = Peer("idle")
    await serve(buses, peer)
    watching = await buses()
    states = followed()
    states.watch(watching)
    await states.wait()
    assert states.value("peer") == "idle"
    impostor = await buses()
    await impostor.send(
        Message.new_signal(
            PATH,
            "org.freedesktop.DBus.Properties",
            "PropertiesChanged",
            "sa{sv}as",
            [NAME, {"State": Variant("s", "fullscreen")}, []],
        )
    )
    # One round trip on the watching connection, so the signal, if delivered, has been handled.
    await impostor.call(
        Message(
            destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus",
            member="GetId",
        )
    )
    await watching.call(
        Message(
            destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus",
            member="GetId",
        )
    )
    assert states.value("peer") == "idle"
    peer.show("passive")
    await until(lambda: states.value("peer") == "passive")
    await states.close()


def assistant_button(name=NAME):
    """The assistant's push-to-talk button, as the README sets it up, calling `name`."""

    def call(command, **extra):
        request = json.dumps({"id": "{id}", "command": command, **extra})
        target = f"service = '{name}', path = '{PATH}', interface = '{name}', method = 'Execute'"
        return f"{{ dbus = {{ {target}, args = ['{request}'] }} }}"

    return parse(
        "[buttons.voice]\nkey = 'KEY_VOICECOMMAND'\n[buttons.voice.global]\n"
        f"press = {call('prepare')}\ntap = {call('toggle', source='remote')}\n"
        f"hold = {call('activate', source='remote', mode='hold')}\nrelease = {call('finish')}\n"
    )


async def router_on(connect, name=NAME):
    calls, runner = await runner_on(connect)
    clock = FakeClock()
    router = Router(
        assistant_button(name), sink=FakeSink(), tv=FakeTv(), apps=FakeApps(), actions=runner, clock=clock
    )
    return calls, router, clock


def voice(value):
    return InputEvent("kbd", keycodes.EV_KEY, keycodes.code("KEY_VOICECOMMAND"), value)


def commands(peer):
    return [{k: v for k, v in json.loads(r).items() if k != "id"} for r in peer.requests]


async def test_the_assistant_button_pressed_briefly_prepares_then_toggles(buses):
    peer = Peer()
    await serve(buses, peer)
    calls, router, clock = await router_on(buses)
    router.handle(voice(1))
    await calls.wait()
    assert commands(peer) == [{"command": "prepare"}]
    clock.advance(0.3)
    router.handle(voice(0))
    clock.advance(5)
    await calls.wait()
    assert commands(peer) == [{"command": "prepare"}, {"command": "toggle", "source": "remote"}]


async def test_the_assistant_button_held_prepares_listens_and_finishes(buses):
    peer = Peer()
    await serve(buses, peer)
    calls, router, clock = await router_on(buses)
    router.handle(voice(1))
    clock.advance(0.6)
    for _ in range(5):
        router.handle(voice(2))  # auto-repeat while held
    await calls.wait()
    router.handle(voice(0))
    await calls.wait()
    assert commands(peer) == [
        {"command": "prepare"},
        {"command": "activate", "source": "remote", "mode": "hold"},
        {"command": "finish"},
    ]


async def test_letting_go_with_the_assistant_not_running_is_no_warning(buses, caplog):
    calls, router, clock = await router_on(buses, name="org.bigscreen.RemoteTest.Absent")
    with caplog.at_level(logging.INFO):
        router.handle(voice(1))
        clock.advance(0.6)
        await calls.wait()
        router.handle(voice(0))
        await calls.wait()
    records = [r for r in caplog.records if r.name == "bigscreen_remote.adapters.bus_calls"]
    assert [r.levelno for r in records] == [logging.WARNING, logging.WARNING, logging.INFO]
    # The bus answers NameHasNoOwner, not ServiceUnknown, only to a call that asks not to start
    # anything: the release would not have started the assistant.
    assert "ServiceUnknown" in records[0].getMessage()
    assert "NameHasNoOwner" in records[-1].getMessage()
