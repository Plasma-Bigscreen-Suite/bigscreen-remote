"""The quick menu on a double tap, and the overlay actions, against a private bus that can start a
stand-in Glance.

Unlike tests/component/test_real_bus.py, this bus knows one service file: org.bigscreen.Glance,
whose program is tests/fixtures/glance_stub.py. It lives in a temporary folder of its own, so
nothing on the machine is reached or started. Skipped where there is no dbus-daemon; in CI that
is a failure instead."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import pytest
from dbus_next import Message
from dbus_next.aio import MessageBus
from dbus_next.service import PropertyAccess, ServiceInterface, dbus_property, method

from bigscreen_remote import keycodes, presets
from bigscreen_remote.actions import ActionRunner
from bigscreen_remote.adapters.bus_calls import SessionCalls
from bigscreen_remote.adapters.states import BusStates
from bigscreen_remote.config import parse
from bigscreen_remote.ports import InputEvent
from bigscreen_remote.router import Router
from bigscreen_remote.settings import GLANCE_STATE, overlay_action
from bigscreen_remote.tomlwriter import dumps
from tests.fakes import FakeApps, FakeClock, FakeRunner, FakeSink, FakeTv

DAEMON = shutil.which("dbus-daemon")
pytestmark = pytest.mark.skipif(DAEMON is None and not os.environ.get("CI"), reason="needs dbus-daemon")
STUB = Path(__file__).parents[1] / "fixtures" / "glance_stub.py"
GLANCE = "org.bigscreen.Glance"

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
    """A private bus whose only service file starts the stand-in Glance; yields its address and
    the file the stand-in records its requests in."""
    assert DAEMON, "dbus-daemon is missing; ci.yml installs it with apt-packages"
    folder = Path(tempfile.mkdtemp(prefix="bsr-activation-"))
    services = folder / "services"
    services.mkdir()
    record = folder / "requests.jsonl"
    (services / f"{GLANCE}.service").write_text(
        f"[D-BUS Service]\nName={GLANCE}\nExec={sys.executable} -I {STUB} {record}\n"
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
        daemon.terminate()  # the stand-in leaves when its bus goes away
        daemon.wait(timeout=5)
        shutil.rmtree(folder, ignore_errors=True)


def quick_menu() -> dict:
    (preset,) = [p for p in presets.load([presets.shipped_path()]) if p.id == "glance-tv-controls"]
    return presets.build(preset, "")


def assistant(command: str, name: str = "org.bigscreen.Assist") -> dict:
    request = json.dumps({"id": "{id}", "command": command, "source": "remote"})
    target = {"service": name, "path": "/org/bigscreen/Assist", "interface": name, "method": "Execute"}
    return {"dbus": {**target, "args": [request]}}


async def rig(address, binding):
    bus = await MessageBus(bus_address=address).connect()
    calls = SessionCalls()
    calls.attach(bus)
    runner = ActionRunner(sink=FakeSink(), tv=FakeTv(), commands=FakeRunner(), bus=calls)
    button = {"key": "KEY_VOICECOMMAND", "global": binding}
    config = parse(dumps({"buttons": {"voice": button}}, inline_depth=4))
    clock = FakeClock()
    router = Router(config, sink=FakeSink(), tv=FakeTv(), apps=FakeApps(), actions=runner, clock=clock)
    return bus, calls, router, clock


def voice(router, *values):
    for value in values:
        router.handle(InputEvent("kbd", keycodes.EV_KEY, keycodes.code("KEY_VOICECOMMAND"), value))


async def glance_running(bus) -> bool:
    answer = await bus.call(
        Message(
            destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus",
            member="NameHasOwner",
            signature="s",
            body=[GLANCE],
        )
    )
    return answer.body[0]


def requests(record: Path) -> list[dict]:
    if not record.exists():
        return []
    return [json.loads(line) for line in record.read_text().splitlines()]


async def test_a_double_tap_starts_glance_and_opens_the_quick_menu_once(private_bus):
    address, record = private_bus
    bus, calls, router, clock = await rig(address, {"tap": assistant("toggle"), "double": quick_menu()})
    assert not await glance_running(bus)
    voice(router, 1, 0)
    clock.advance(0.1)
    voice(router, 1, 0)
    clock.advance(1)
    await calls.wait()
    (request,) = requests(record)
    assert {k: v for k, v in request.items() if k != "id"} == {"command": "open", "experience": "tv-controls"}
    first = uuid.UUID(request["id"])
    assert await glance_running(bus)
    # The next double tap reaches the running Glance, with an id of its own.
    voice(router, 1, 0, 1, 0)
    clock.advance(1)
    await calls.wait()
    assert len(requests(record)) == 2
    assert uuid.UUID(requests(record)[1]["id"]) != first
    bus.disconnect()


async def test_a_single_tap_neither_starts_glance_nor_calls_it(private_bus):
    address, record = private_bus
    bus, calls, router, clock = await rig(address, {"tap": assistant("toggle"), "double": quick_menu()})
    voice(router, 1, 0)
    clock.advance(1)  # the single tap goes to the assistant, which is not installed here
    await calls.wait()
    assert requests(record) == []
    assert not await glance_running(bus)
    bus.disconnect()


async def test_a_call_made_as_the_button_is_let_go_does_not_start_glance(private_bus):
    address, record = private_bus
    binding = {"hold": assistant("activate"), "release": quick_menu()}
    bus, calls, router, clock = await rig(address, binding)
    voice(router, 1)
    clock.advance(0.6)
    voice(router, 0)
    await calls.wait()
    assert requests(record) == []
    assert not await glance_running(bus)
    bus.disconnect()


# The overlay actions: a press while Glance shows a passive overlay calls Glance once; at any other
# time the button does what it always did. Here Glance is a stand-in on the same private bus, with
# the `State` property the remote's `when` list reads.


class OverlayGlance(ServiceInterface):
    """Glance as the remote sees it: `Execute`, and `State` with its PropertiesChanged."""

    def __init__(self, state: str = "idle") -> None:
        super().__init__(GLANCE)
        self.state = state
        self.requests: list[dict] = []

    @method()
    def Execute(self, request: "s") -> "s":  # noqa: F821
        self.requests.append(json.loads(request))
        return json.dumps({"id": self.requests[-1]["id"], "ok": True, "result": {}})

    @dbus_property(access=PropertyAccess.READ)
    def State(self) -> "s":  # noqa: F821
        return self.state

    def show(self, state: str) -> None:
        self.state = state
        self.emit_properties_changed({"State": state})


class OlderGlance(ServiceInterface):
    """A Glance with `Execute` and no `State`."""

    def __init__(self) -> None:
        super().__init__(GLANCE)
        self.requests: list[str] = []

    @method()
    def Execute(self, request: "s") -> "s":  # noqa: F821
        self.requests.append(request)
        return json.dumps({"id": json.loads(request)["id"], "ok": True, "result": {}})


async def serve_glance(address, interface):
    bus = await MessageBus(bus_address=address).connect()
    bus.export("/org/bigscreen/Glance", interface)
    await bus.request_name(GLANCE)
    return bus


async def overlay_rig(address, slot):
    """The lights button, as the settings app leaves it after "Dismiss the overlay" on `slot`."""
    bus = await MessageBus(bus_address=address).connect()
    calls = SessionCalls()
    calls.attach(bus)
    commands = FakeRunner()
    runner = ActionRunner(sink=FakeSink(), tv=FakeTv(), commands=commands, bus=calls)
    entry = {"state": "glance", "equals": "passive", "inherit": True, slot: overlay_action("dismiss")}
    button = {
        "key": "KEY_COMPOSE",
        "global": {"tap": {"command": ["lights", "cycle"]}, "hold": {"command": ["lights", "off"]}},
        "when": [entry],
    }
    config = parse(dumps({"state": {"glance": GLANCE_STATE}, "buttons": {"lights": button}}, inline_depth=4))
    states = BusStates(config.states)
    states.watch(bus)
    clock = FakeClock()
    router = Router(
        config, sink=FakeSink(), tv=FakeTv(), apps=FakeApps(), actions=runner, clock=clock, states=states
    )
    return bus, calls, states, router, clock, commands


def lights(router, *values):
    for value in values:
        router.handle(InputEvent("kbd", keycodes.EV_KEY, keycodes.code("KEY_COMPOSE"), value))


async def until(condition, timeout_s=5.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while not condition():
        assert loop.time() < deadline, "timed out"
        await asyncio.sleep(0.01)


async def test_a_double_tap_while_an_overlay_shows_dismisses_it_once(private_bus):
    address, record = private_bus
    glance = OverlayGlance("passive")
    glance_bus = await serve_glance(address, glance)
    bus, calls, states, router, clock, commands = await overlay_rig(address, "double")
    await until(lambda: states.value("glance") == "passive")
    lights(router, 1, 0)
    clock.advance(0.1)
    lights(router, 1, 0)
    clock.advance(1)
    await calls.wait()
    (request,) = glance.requests
    assert request["command"] == "dismiss" and set(request) == {"id", "command"}
    assert commands.started == [], "the button's own tap did not run as well"
    # Glance says the overlay is gone: the same button cycles the lights again, at once.
    glance.show("idle")
    await until(lambda: states.value("glance") == "idle")
    lights(router, 1, 0)
    await calls.wait()
    assert [argv for argv, _, _ in commands.started] == [("lights", "cycle")]
    assert len(glance.requests) == 1
    assert requests(record) == [], "the stand-in that D-Bus would start was never needed"
    await states.close()
    bus.disconnect()
    glance_bus.disconnect()


async def test_with_an_overlay_the_other_gestures_stay_the_buttons_own(private_bus):
    address, _ = private_bus
    glance = OverlayGlance("passive")
    glance_bus = await serve_glance(address, glance)
    bus, calls, states, router, clock, commands = await overlay_rig(address, "tap")
    await until(lambda: states.value("glance") == "passive")
    lights(router, 1)
    clock.advance(0.6)
    lights(router, 0)
    await calls.wait()
    assert [argv for argv, _, _ in commands.started] == [("lights", "off")]
    assert glance.requests == []
    lights(router, 1, 0)
    await calls.wait()
    assert [request["command"] for request in glance.requests] == ["dismiss"]
    await states.close()
    bus.disconnect()
    glance_bus.disconnect()


@pytest.mark.parametrize("shown", ["idle", "interactive", "fullscreen"])
async def test_without_a_passive_overlay_the_button_does_its_normal_action(private_bus, shown):
    address, _ = private_bus
    glance = OverlayGlance(shown)
    glance_bus = await serve_glance(address, glance)
    bus, calls, states, router, _, commands = await overlay_rig(address, "tap")
    await until(lambda: states.value("glance") == shown)
    lights(router, 1, 0)
    await calls.wait()
    assert [argv for argv, _, _ in commands.started] == [("lights", "cycle")]
    assert glance.requests == []
    await states.close()
    bus.disconnect()
    glance_bus.disconnect()


async def test_with_no_glance_running_the_press_is_normal_and_starts_nothing(private_bus):
    address, record = private_bus
    bus, calls, states, router, _, commands = await overlay_rig(address, "tap")
    await states.wait()
    lights(router, 1, 0)
    await calls.wait()
    assert [argv for argv, _, _ in commands.started] == [("lights", "cycle")]
    assert not await glance_running(bus), "reading the state never starts Glance"
    assert requests(record) == []
    await states.close()
    bus.disconnect()


async def test_an_older_glance_without_state_leaves_the_button_as_it_was(private_bus):
    address, _ = private_bus
    glance = OlderGlance()
    glance_bus = await serve_glance(address, glance)
    bus, calls, states, router, _, commands = await overlay_rig(address, "tap")
    await states.wait()
    assert states.value("glance") is None
    lights(router, 1, 0)
    await calls.wait()
    assert [argv for argv, _, _ in commands.started] == [("lights", "cycle")]
    assert glance.requests == []
    await states.close()
    bus.disconnect()
    glance_bus.disconnect()
