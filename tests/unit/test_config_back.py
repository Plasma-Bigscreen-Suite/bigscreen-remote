"""What Back's routing needs from the config: a `when` entry that leaves the key as normal, and
the built-in state `previous_app`."""

import pytest

from bigscreen_remote.actions import CecSpec, FocusSpec
from bigscreen_remote.config import BUILTIN_STATES, Binding, parse
from tests.unit.test_config import errors_of
from tests.unit.test_config_states import GLANCE


def back(entries: str) -> str:
    return GLANCE + "\n[buttons.back]\nkey = 'KEY_BACK'\nwhen = [" + entries + "]\n"


def test_an_entry_can_leave_the_key_as_normal():
    config = parse(back("{ state = 'glance', in = ['interactive', 'fullscreen'], normal = true }"))
    (button,) = config.buttons.values()
    (condition,) = button.when
    assert condition.binding is None
    assert condition.values == ("interactive", "fullscreen")


def test_a_normal_entry_stops_the_search():
    config = parse(
        back(
            "{ state = 'glance', equals = 'fullscreen', normal = true },"
            "{ state = 'glance', in = ['fullscreen', 'passive'], tap = { cec = 'as' } }"
        )
        + "global = { tap = { cec = 'mute' } }\n"
    )
    (button,) = config.buttons.values()
    values = {"glance": "fullscreen"}
    assert button.binding_for(None, values.get) is None
    values["glance"] = "passive"
    assert button.binding_for(None, values.get) == Binding((CecSpec("as"),))
    values["glance"] = "idle"
    assert button.binding_for(None, values.get) == Binding((CecSpec("mute"),))


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        (
            "{ state = 'glance', equals = 'x', normal = false }",
            "buttons.back.when[0].normal: must be true; leave it out for an action",
        ),
        (
            "{ state = 'glance', equals = 'x', normal = 'yes' }",
            "buttons.back.when[0].normal: must be true; leave it out for an action",
        ),
        (
            "{ state = 'glance', equals = 'x', normal = true, tap = { cec = 'as' } }",
            "buttons.back.when[0]: normal = true leaves the key as it is; "
            "it takes no tap, hold, double, repeat, press, release or inherit",
        ),
        (
            "{ state = 'glance', equals = 'x', normal = true, repeat = true }",
            "buttons.back.when[0]: normal = true leaves the key as it is; "
            "it takes no tap, hold, double, repeat, press, release or inherit",
        ),
        (
            "{ state = 'glance', equals = 'x', normal = true, bogus = 1 }",
            "buttons.back.when[0].bogus: unknown setting",
        ),
    ],
)
def test_normal_is_true_and_alone(entry, message):
    assert errors_of(back(entry)) == [message]


def test_normal_is_only_for_when_entries():
    text = "[buttons.back]\nkey = 'KEY_BACK'\nglobal = { normal = true }\n"
    assert errors_of(text) == ["buttons.back.global.normal: unknown setting"]


def test_previous_app_is_a_state_without_a_table():
    assert "previous_app" in BUILTIN_STATES
    config = parse(
        "[buttons.back]\nkey = 'KEY_BACK'\n"
        "when = [{ state = 'previous_app', equals = 'true', tap = { focus = 'previous' } }]\n"
    )
    (button,) = config.buttons.values()
    assert button.when[0].binding == Binding((FocusSpec("previous"),))
    assert config.states == {}


def test_a_state_table_of_the_same_name_keeps_its_meaning():
    """A file that named its own state previous_app before it was built in still means that."""
    text = (
        "[state.previous_app]\nservice = 'org.example.A'\npath = '/a'\ninterface = 'org.example.A'\n"
        "property = 'P'\n"
        "[buttons.back]\nkey = 'KEY_BACK'\n"
        "when = [{ state = 'previous_app', equals = 'x', tap = { cec = 'as' } }]\n"
    )
    assert set(parse(text).states) == {"previous_app"}


def test_any_other_name_still_needs_its_table():
    text = (
        "[buttons.back]\nkey = 'KEY_BACK'\n"
        "when = [{ state = 'previous', equals = 'true', tap = { cec = 'as' } }]\n"
    )
    assert errors_of(text) == ["buttons.back.when[0].state: there is no [state.previous] table"]
