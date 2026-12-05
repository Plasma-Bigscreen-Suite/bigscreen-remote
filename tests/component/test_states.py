"""The states a button's `when` list tests, followed on a stand-in session bus."""

import asyncio
import logging

from dbus_next import Variant
from dbus_next.constants import MessageFlag

from bigscreen_remote.adapters.states import BusStates
from bigscreen_remote.config import StateConfig
from tests.fake_dbus import FakeMessageBus, FakePeer, error, reply, signal

NAME, PATH = "org.bigscreen.Glance", "/org/bigscreen/Glance"
GLANCE = StateConfig(NAME, PATH, NAME, "State")
OWNER_RULE = (
    "type='signal',sender='org.freedesktop.DBus',interface='org.freedesktop.DBus',"
    "member='NameOwnerChanged',arg0='org.bigscreen.Glance'"
)
CHANGE_RULE = (
    "type='signal',sender='org.bigscreen.Glance',path='/org/bigscreen/Glance',"
    "interface='org.freedesktop.DBus.Properties',member='PropertiesChanged',arg0='org.bigscreen.Glance'"
)


async def started(states=None, **properties):
    bus = FakeMessageBus()
    peer = FakePeer(bus, NAME, PATH, **(properties or {"State": "passive"}))
    watched = BusStates(states or {"glance": GLANCE}, read_timeout_s=0.05)
    watched.watch(bus)
    await watched.wait()
    return bus, peer, watched


def changed(peer, values, invalidated=(), *, sender=None, path=PATH, interface=NAME):
    return signal(
        "org.freedesktop.DBus.Properties",
        "PropertiesChanged",
        interface,
        {key: Variant("s", value) for key, value in values.items()},
        list(invalidated),
        path=path,
        sender=sender or peer.unique,
    )


async def test_values_are_read_at_start():
    bus, _, states = await started()
    assert states.value("glance") == "passive"
    assert states.value("other") is None
    assert set(bus.calls[:2]) == {("AddMatch", (OWNER_RULE,)), ("AddMatch", (CHANGE_RULE,))}
    assert bus.calls[2] == ("GetNameOwner", (NAME,))
    get = bus.messages[3]
    assert (get.destination, get.path, get.interface, get.member) == (
        NAME,
        PATH,
        "org.freedesktop.DBus.Properties",
        "Get",
    )
    assert get.body == [NAME, "State"]
    assert get.flags & MessageFlag.NO_AUTOSTART, "reading a state never starts its service"


async def test_nothing_is_known_before_the_bus_is_there():
    states = BusStates({"glance": GLANCE})
    assert states.value("glance") is None
    states.set_states({})  # a reload before the bus is there only changes what is followed
    await states.wait()
    assert states.value("glance") is None


async def test_a_change_is_taken_from_the_signal():
    bus, peer, states = await started()
    peer.set("State", "fullscreen")
    assert states.value("glance") == "fullscreen"
    peer.set("Version", "2.0")
    assert states.value("glance") == "fullscreen"
    assert bus.members().count("Get") == 1, "nothing is asked at a change"


async def test_a_change_from_anyone_but_the_owner_or_elsewhere_is_ignored():
    bus, peer, states = await started()
    bus.emit(changed(peer, {"State": "idle"}, sender=":1.99"))
    bus.emit(changed(peer, {"State": "idle"}, path="/org/bigscreen/Other"))
    bus.emit(changed(peer, {"State": "idle"}, interface="org.bigscreen.Other"))
    bus.emit(signal("org.example.Other", "PropertiesChanged", NAME, {"State": Variant("s", "idle")}, []))
    assert states.value("glance") == "passive"


async def test_an_invalidated_property_is_read_again():
    _, peer, states = await started()
    peer.invalidate("State", "interactive")
    assert states.value("glance") is None, "not known until the answer is in"
    await states.wait()
    assert states.value("glance") == "interactive"


async def test_a_service_that_stops_makes_its_states_unknown_and_a_new_start_reads_them():
    bus, peer, states = await started()
    peer.stop()
    assert states.value("glance") is None
    bus.emit(changed(peer, {"State": "passive"}))  # the old owner no longer counts
    assert states.value("glance") is None
    peer.properties["State"] = "idle"
    peer.start(":1.77")
    await states.wait()
    assert states.value("glance") == "idle"
    peer.set("State", "passive")
    assert states.value("glance") == "passive"


async def test_a_service_that_is_not_running_at_start_is_unknown_until_it_starts():
    bus = FakeMessageBus()
    peer = FakePeer(bus, NAME, PATH, State="passive")
    peer.running = False
    states = BusStates({"glance": GLANCE})
    states.watch(bus)
    await states.wait()
    assert states.value("glance") is None
    assert "Get" not in bus.members()
    peer.start(":1.60")
    await states.wait()
    assert states.value("glance") == "passive"


async def test_only_the_bus_says_who_owns_a_name():
    bus, peer, states = await started()
    forged = signal("org.freedesktop.DBus", "NameOwnerChanged", NAME, peer.unique, "", sender=":1.99")
    bus.emit(forged)
    other = signal(
        "org.freedesktop.DBus",
        "NameOwnerChanged",
        "org.example.Other",
        "",
        ":1.5",
        sender="org.freedesktop.DBus",
    )
    bus.emit(other)
    assert states.value("glance") == "passive"


async def test_a_property_that_cannot_be_read_is_unknown(caplog):
    with caplog.at_level(logging.WARNING):
        _, _, states = await started({"glance": StateConfig(NAME, PATH, NAME, "Missing")})
    assert states.value("glance") is None
    assert "Cannot read the state glance; its conditions do not apply: " in caplog.text
    assert "org.freedesktop.DBus.Error.UnknownProperty" in caplog.text


class SlowGetBus(FakeMessageBus):
    """Answers Properties.Get only when `answer` is set."""

    def __init__(self):
        super().__init__()
        self.answer = asyncio.Event()

    async def call(self, message):
        if message.member == "Get":
            self.messages.append(message)
            await self.answer.wait()
        return await super().call(message)


async def test_no_answer_in_time_is_unknown(caplog):
    bus = SlowGetBus()
    FakePeer(bus, NAME, PATH, State="passive")
    states = BusStates({"glance": GLANCE}, read_timeout_s=0.01)
    with caplog.at_level(logging.WARNING):
        states.watch(bus)
        await states.wait()
    assert states.value("glance") is None
    assert "Cannot read the state glance; its conditions do not apply: no answer" in caplog.text


async def test_an_answer_older_than_a_change_is_not_used():
    bus = SlowGetBus()
    peer = FakePeer(bus, NAME, PATH, State="passive")
    states = BusStates({"glance": GLANCE})
    states.watch(bus)
    for _ in range(5):
        await asyncio.sleep(0)
    peer.set("State", "fullscreen")  # arrives while the Get is on its way
    peer.properties["State"] = "passive"  # what the late answer will say
    bus.answer.set()
    await states.wait()
    assert states.value("glance") == "fullscreen"


async def test_a_read_for_a_state_no_longer_in_the_config_is_dropped():
    _, peer, states = await started()
    peer.invalidate("State", "idle")  # a read is on its way
    states.set_states({})
    await states.wait()
    assert states.value("glance") is None


async def test_a_bus_that_refuses_the_signals_still_gives_the_values(caplog):
    bus = FakeMessageBus()
    FakePeer(bus, NAME, PATH, State="passive")
    bus.replies["AddMatch"] = OSError("refused")
    states = BusStates({"glance": GLANCE})
    with caplog.at_level(logging.WARNING):
        states.watch(bus)
        await states.wait()
    assert "Cannot follow the states of the config; their conditions may not apply: refused" in caplog.text
    assert states.value("glance") == "passive"


async def test_a_failed_owner_lookup_is_logged(caplog):
    bus = FakeMessageBus()
    bus.replies["GetNameOwner"] = OSError("gone")
    states = BusStates({"glance": GLANCE})
    with caplog.at_level(logging.WARNING):
        states.watch(bus)
        await states.wait()
    assert "Cannot ask who owns org.bigscreen.Glance: gone" in caplog.text
    assert states.value("glance") is None


async def test_a_reload_follows_the_new_states_only():
    bus, _, states = await started(State="passive", Version="1.0")
    states.set_states({"glance": GLANCE})  # unchanged: nothing is asked again
    await states.wait()
    asked = len(bus.calls)
    version = StateConfig(NAME, PATH, NAME, "Version")
    states.set_states({"version": version})
    assert states.value("glance") is None
    await states.wait()
    assert bus.calls[asked:] == [
        ("GetNameOwner", (NAME,)),
        ("Get", (NAME, "Version")),
    ], "the signal rules are the same, so they are neither removed nor added"
    assert states.value("version") == "1.0"
    assert states.value("glance") is None
    states.set_states(
        {
            "assist": StateConfig(
                "org.bigscreen.Assist", "/org/bigscreen/Assist", "org.bigscreen.Assist", "State"
            )
        }
    )
    await states.wait()
    assert ("RemoveMatch", (OWNER_RULE,)) in bus.calls
    assert ("RemoveMatch", (CHANGE_RULE,)) in bus.calls
    assert states.value("version") is None


async def test_two_states_of_one_service_are_both_followed():
    bus, peer, states = await started(
        {"glance": GLANCE, "version": StateConfig(NAME, PATH, NAME, "Version")}, State="idle", Version="1.0"
    )
    assert (states.value("glance"), states.value("version")) == ("idle", "1.0")
    assert bus.members().count("GetNameOwner") == 1
    peer.stop()
    assert (states.value("glance"), states.value("version")) == (None, None)


async def test_values_are_compared_as_text():
    _, peer, states = await started(
        {
            "flag": StateConfig(NAME, PATH, NAME, "Flag"),
            "count": StateConfig(NAME, PATH, NAME, "Count"),
            "level": StateConfig(NAME, PATH, NAME, "Level"),
        },
        Flag=True,
        Count=3,
        Level=0.5,
    )
    assert (states.value("flag"), states.value("count"), states.value("level")) == ("true", "3", None)
    peer.set("Flag", False)
    assert states.value("flag") == "false"


async def test_other_messages_are_ignored_and_a_broken_signal_is_logged(caplog):
    bus, _, states = await started()
    bus.emit(reply("x"))
    with caplog.at_level(logging.ERROR):
        bus.emit(signal("org.freedesktop.DBus", "NameOwnerChanged", NAME, sender="org.freedesktop.DBus"))
    assert "A state signal could not be used" in caplog.text
    assert states.value("glance") == "passive"


async def test_close_cancels_what_is_still_asked():
    bus = SlowGetBus()
    FakePeer(bus, NAME, PATH, State="passive")
    states = BusStates({"glance": GLANCE}, read_timeout_s=60)
    states.watch(bus)
    for _ in range(5):
        await asyncio.sleep(0)
    await states.close()
    await asyncio.sleep(0)
    assert states.value("glance") is None
    assert not any(not task.done() for task in states._tasks)


async def test_an_error_answer_to_the_owner_lookup_means_not_running():
    bus = FakeMessageBus()
    bus.replies["GetNameOwner"] = error("org.freedesktop.DBus.Error.NameHasNoOwner")
    states = BusStates({"glance": GLANCE})
    states.watch(bus)
    await states.wait()
    assert "Get" not in bus.members()
