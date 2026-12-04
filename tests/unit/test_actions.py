import logging
from dataclasses import dataclass

import pytest

from bigscreen_remote import actions
from bigscreen_remote.actions import (
    ActionError,
    ActionRunner,
    CecSpec,
    CommandSpec,
    KeysSpec,
    parse_action,
)
from tests.fakes import FakeRunner, FakeSink, FakeTv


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
