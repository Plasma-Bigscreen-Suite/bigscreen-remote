import logging
from dataclasses import dataclass

import pytest

from bigscreen_remote import actions
from bigscreen_remote.actions import (
    ActionError,
    ActionRunner,
    CecSpec,
    CommandSpec,
    DbusSpec,
    KeysSpec,
    parse_action,
)
from tests.fakes import FakeBusCaller, FakeRunner, FakeSink, FakeTv


def make():
    sink, tv, commands = FakeSink(), FakeTv(), FakeRunner()
    return ActionRunner(sink=sink, tv=tv, commands=commands), sink, tv, commands


def test_parse_keys():
    assert parse_action({"keys": ["KEY_LEFTCTRL", "KEY_F"]}, "p") == KeysSpec((29, 33))


def test_parse_command():
    assert parse_action({"command": ["lights", "off"]}, "p") == CommandSpec(("lights", "off"))


def test_command_timeout_defaults_to_ten_seconds():
    assert parse_action({"command": ["x"]}, "p").timeout_s == 10.0


def test_parse_command_timeout():
    assert parse_action({"command": ["x"], "timeout_s": 3}, "p").timeout_s == 3.0


def test_parse_cec_named():
    assert parse_action({"cec": "volup"}, "p") == CecSpec("volup")


def test_parse_cec_raw_is_normalised():
    assert parse_action({"cec": " TX  15:44:41 "}, "p") == CecSpec("tx 15:44:41")


@pytest.mark.parametrize(
    "table,needle",
    [
        ({}, "needs one of"),
        ({"keys": ["KEY_A"], "cec": "as"}, "only one of"),
        ({"keys": []}, "at least one key"),
        ({"keys": "KEY_A"}, "list of key names"),
        ({"keys": ["KEY_NOPE"]}, "unknown key 'KEY_NOPE'"),
        ({"keys": [5]}, "list of key names"),
        ({"command": "ls -l"}, "list of strings"),
        ({"command": ["ls", 5]}, "list of strings"),
        ({"command": []}, "at least one"),
        ({"cec": "tx zz"}, "invalid CEC frame"),
        ({"cec": "reboot"}, "unknown CEC command"),
        ({"cec": 5}, "must be text"),
        ({"bogus": 1}, "unknown action 'bogus'"),
        ({"command": ["x"], "timeout_s": 0}, "timeout_s"),
        ({"command": ["x"], "timeout_s": "soon"}, "timeout_s"),
        ({"command": ["x"], "timeout_s": True}, "timeout_s"),
        ({"keys": ["KEY_A"], "timeout_s": 3}, "unknown setting 'timeout_s'"),
        ("volup", "must be a table"),
    ],
)
def test_parse_errors_name_the_path(table, needle):
    with pytest.raises(ActionError, match=r"^buttons\.a\.tap: ") as error:
        parse_action(table, "buttons.a.tap")
    assert needle in str(error.value)


def test_run_keys_presses_in_order_and_releases_in_reverse():
    runner, sink, _, _ = make()
    runner.run(KeysSpec((29, 33)), owner="a")
    assert sink.events == [("press", 29), ("press", 33), ("release", 33), ("release", 29)]


def test_run_command_starts_runner():
    runner, _, _, commands = make()
    runner.run(CommandSpec(("lights", "off"), 4.0), owner="lights")
    assert commands.started == [(("lights", "off"), 4.0, "lights")]


def test_run_command_refused_is_logged_not_raised(caplog):
    runner, _, _, commands = make()
    commands.busy = True
    with caplog.at_level(logging.WARNING):
        runner.run(CommandSpec(("lights", "off")), owner="lights")
    assert "lights" in caplog.text
    assert "not started" in caplog.text


def test_run_cec_sends_to_tv():
    runner, _, tv, _ = make()
    runner.run(CecSpec("tx 15:44:41"), owner="a")
    assert tv.sent == ["tx 15:44:41"]


def test_runner_exception_is_logged_not_raised(caplog):
    runner, _, tv, _ = make()
    tv.send_error = RuntimeError("adapter gone")
    with caplog.at_level(logging.ERROR):
        runner.run(CecSpec("as"), owner="star")
    assert "star" in caplog.text
    assert "adapter gone" in caplog.text


def test_register_adds_a_new_action_type(monkeypatch):
    monkeypatch.setattr(actions, "_TYPES", dict(actions._TYPES))
    monkeypatch.setattr(actions, "_RUNNERS", dict(actions._RUNNERS))

    @dataclass(frozen=True)
    class NoteSpec:
        text: str

    notes = []
    actions.register(
        "note",
        NoteSpec,
        parse=lambda table, path: NoteSpec(str(table["note"])),
        run=lambda runner, spec, owner: notes.append((spec.text, owner)),
    )
    spec = parse_action({"note": "hello"}, "p")
    make()[0].run(spec, owner="a")
    assert notes == [("hello", "a")]


def test_parse_nothing():
    assert parse_action({"nothing": True}, "p") == actions.NothingSpec()


def test_parse_nothing_must_be_true():
    with pytest.raises(ActionError, match="p: nothing must be true"):
        parse_action({"nothing": False}, "p")


def test_run_nothing_does_nothing():
    runner, sink, tv, commands = make()
    runner.run(actions.NothingSpec(), owner="b")
    assert (sink.events, tv.sent, commands.started) == ([], [], [])


# dbus

GLANCE = {
    "service": "org.bigscreen.Glance",
    "path": "/org/bigscreen/Glance",
    "interface": "org.bigscreen.Glance",
    "method": "Execute",
}


def make_dbus(connected=True, ids=("id-1", "id-2")):
    bus = FakeBusCaller(connected)
    fresh = iter(ids)
    runner = ActionRunner(
        sink=FakeSink(), tv=FakeTv(), commands=FakeRunner(), bus=bus, new_id=lambda: next(fresh)
    )
    return runner, bus


def test_parse_dbus():
    spec = parse_action({"dbus": {**GLANCE, "args": ['{"command": "expand"}']}}, "p")
    assert spec == DbusSpec(
        "org.bigscreen.Glance",
        "/org/bigscreen/Glance",
        "org.bigscreen.Glance",
        "Execute",
        "s",
        ('{"command": "expand"}',),
    )


def test_parse_dbus_without_args_sends_none():
    spec = parse_action({"dbus": GLANCE}, "p")
    assert (spec.signature, spec.args) == ("", ())


@pytest.mark.parametrize(
    "value,kind",
    [
        ("text", "s"),
        ("", "s"),
        (0, "i"),
        (-(2**31), "i"),
        (2**31 - 1, "i"),
        (2**31, "x"),
        (-(2**31) - 1, "x"),
        (2**63 - 1, "x"),
        (-(2**63), "x"),
        (0.5, "d"),
        (-1e300, "d"),
        (True, "b"),
        (False, "b"),
    ],
)
def test_each_kind_of_argument_has_its_dbus_type(value, kind):
    spec = parse_action({"dbus": {**GLANCE, "args": [value]}}, "p")
    assert spec.signature == kind
    assert spec.args == (value,)
    assert type(spec.args[0]) is type(value)


def test_the_signature_follows_the_order_of_the_arguments():
    spec = parse_action({"dbus": {**GLANCE, "args": ["a", 1, 2.5, True, 2**40]}}, "p")
    assert spec.signature == "sidbx"


@pytest.mark.parametrize(
    "call,needles",
    [
        ("org.bigscreen.Glance", ["p.dbus: must be a table with service, path, interface and method"]),
        ({}, [f"p.dbus.{key}: is required" for key in ("service", "path", "interface", "method")]),
        ({**GLANCE, "service": ":1.42"}, ["p.dbus.service: must be a D-Bus service name"]),
        ({**GLANCE, "path": "org/bigscreen"}, ["p.dbus.path: must be a D-Bus object path"]),
        ({**GLANCE, "interface": "Glance"}, ["p.dbus.interface: must be a D-Bus interface name"]),
        ({**GLANCE, "method": "Exe.cute"}, ["p.dbus.method: must be a D-Bus member name"]),
        ({**GLANCE, "signature": "s"}, ["p.dbus.signature: unknown setting"]),
        ({**GLANCE, "args": "expand"}, ["p.dbus.args: must be a list"]),
        ({**GLANCE, "args": ["a"] * 256}, ["p.dbus.args: must have at most 255 arguments"]),
        ({**GLANCE, "args": [2**63]}, ["p.dbus.args[0]: must be text, a whole number that fits in 64 bits"]),
        ({**GLANCE, "args": [-(2**63) - 1]}, ["p.dbus.args[0]"]),
        ({**GLANCE, "args": ["a", float("nan")]}, ["p.dbus.args[1]"]),
        ({**GLANCE, "args": [float("inf")]}, ["p.dbus.args[0]"]),
        ({**GLANCE, "args": ["nul\0"]}, ["p.dbus.args[0]"]),
        ({**GLANCE, "args": [["a"], {"b": 1}]}, ["p.dbus.args[0]", "p.dbus.args[1]"]),
        (
            {"service": "x", "path": "y", "args": [None]},
            [
                "p.dbus.service: must be",
                "p.dbus.path: must be",
                "p.dbus.interface: is required",
                "p.dbus.method: is required",
                "p.dbus.args[0]: must be",
            ],
        ),
    ],
)
def test_parse_dbus_reports_every_problem(call, needles):
    with pytest.raises(ActionError) as error:
        parse_action({"dbus": call}, "p")
    lines = str(error.value).splitlines()
    assert len(lines) == len(needles)
    for line, needle in zip(lines, needles, strict=True):
        assert line.startswith(needle)


def test_parse_dbus_takes_no_other_setting_beside_it():
    with pytest.raises(ActionError, match="unknown setting 'timeout_s' for a dbus action"):
        parse_action({"dbus": GLANCE, "timeout_s": 3}, "p")


def test_run_dbus_calls_the_method_and_does_not_wait():
    runner, bus = make_dbus()
    runner.run(DbusSpec(**GLANCE, signature="sib", args=("a", 1, True)), owner="info")
    assert bus.calls == [
        (
            "org.bigscreen.Glance",
            "/org/bigscreen/Glance",
            "org.bigscreen.Glance",
            "Execute",
            "sib",
            ["a", 1, True],
            actions.DBUS_TIMEOUT_S,
            "info",
        )
    ]


def test_run_dbus_puts_a_new_id_in_place_of_the_placeholder_at_each_press():
    runner, bus = make_dbus()
    spec = DbusSpec(**GLANCE, signature="ssi", args=('{"id": "{id}", "command": "expand"}', "{id}/{id}", 7))
    runner.run(spec, owner="info")
    runner.run(spec, owner="info")
    assert [call[5] for call in bus.calls] == [
        ['{"id": "id-1", "command": "expand"}', "id-1/id-1", 7],
        ['{"id": "id-2", "command": "expand"}', "id-2/id-2", 7],
    ]
    assert spec.args[1] == "{id}/{id}", "the config itself is not changed"


def test_only_the_id_placeholder_is_filled_in():
    runner, bus = make_dbus()
    runner.run(DbusSpec(**GLANCE, signature="s", args=("{app} {key} {text} $HOME {ID}",)), owner="a")
    assert bus.calls[0][5] == ["{app} {key} {text} $HOME {ID}"]


def test_the_default_id_is_a_new_uuid_every_time():
    import uuid

    bus = FakeBusCaller()
    runner = ActionRunner(sink=FakeSink(), tv=FakeTv(), commands=FakeRunner(), bus=bus)
    spec = DbusSpec(**GLANCE, signature="s", args=("{id}",))
    runner.run(spec, owner="a")
    runner.run(spec, owner="a")
    first, second = (uuid.UUID(call[5][0]) for call in bus.calls)
    assert first.version == 4 and first != second
    assert 1 <= len(str(first)) <= 128


@pytest.mark.parametrize("connected", [False, None])
def test_run_dbus_without_a_session_bus_is_logged_not_raised(caplog, connected):
    if connected is None:
        runner = make()[0]  # no bus given at all
    else:
        runner, _ = make_dbus(connected=False)
    with caplog.at_level(logging.WARNING):
        runner.run(DbusSpec(**GLANCE), owner="info")
    assert "D-Bus call of button info not made, there is no session bus" in caplog.text
    assert "org.bigscreen.Glance.Execute" in caplog.text


def test_a_quiet_action_makes_a_quiet_call_and_the_next_one_is_not():
    runner, bus = make_dbus()
    spec = DbusSpec(**GLANCE, signature="s", args=("x",))
    runner.run(spec, owner="a", quiet=True)
    runner.run(spec, owner="a")
    assert bus.quiet == [True, False]
    assert runner.quiet is False
