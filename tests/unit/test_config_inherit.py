"""A `when` entry with `inherit = true`: the gestures it sets win while it holds, and the button
keeps the rest of what it does."""

import pytest

from bigscreen_remote.actions import CecSpec
from bigscreen_remote.config import Binding, Condition, parse
from tests.unit.test_config import errors_of
from tests.unit.test_config_states import button

AS, MUTE, VOLUP, VOLDOWN, ON = (CecSpec(name) for name in ("as", "mute", "volup", "voldown", "on"))
PASSIVE = lambda name: "passive"  # noqa: E731
IDLE = lambda name: "idle"  # noqa: E731


def star(lines):
    (found,) = parse(button(lines)).buttons.values()
    return found


def test_inherit_is_read_and_is_off_by_default():
    found = star(
        "when = [\n"
        "  { state = 'glance', equals = 'passive', inherit = true, tap = { cec = 'as' } },\n"
        "  { state = 'glance', equals = 'idle', tap = { cec = 'mute' } },\n"
        "]\n"
    )
    assert found.when == (
        Condition("glance", ("passive",), Binding((AS,)), True),
        Condition("glance", ("idle",), Binding((MUTE,))),
    )


def test_an_entry_without_inherit_still_replaces_the_whole_binding():
    found = star(
        "global = { tap = { cec = 'volup' }, hold = { cec = 'voldown' } }\n"
        "when = [{ state = 'glance', equals = 'passive', double = { cec = 'as' } }]\n"
    )
    assert found.binding_for(None, PASSIVE) == Binding(double=(AS,))


def test_the_slots_an_inheriting_entry_does_not_set_come_from_global():
    found = star(
        "global = { tap = { cec = 'volup' }, hold = { cec = 'voldown' }, press = { cec = 'on' } }\n"
        "when = [{ state = 'glance', equals = 'passive', inherit = true, double = { cec = 'as' } }]\n"
    )
    assert found.binding_for(None, PASSIVE) == Binding((VOLUP,), (VOLDOWN,), press=(ON,), double=(AS,))
    assert found.binding_for(None, IDLE) == found.global_


def test_an_inheriting_entry_takes_the_focused_apps_binding_or_the_default():
    found = star(
        "apps.'org.kde.dolphin' = { tap = { cec = 'volup' } }\n"
        "default = { tap = { cec = 'voldown' } }\n"
        "when = [{ state = 'glance', equals = 'passive', inherit = true, hold = { cec = 'as' } }]\n"
    )
    assert found.binding_for("org.kde.dolphin", PASSIVE) == Binding((VOLUP,), (AS,))
    assert found.binding_for("org.kde.kate", PASSIVE) == Binding((VOLDOWN,), (AS,))


def test_an_inheriting_entry_on_a_button_with_nothing_else_is_the_entry_alone():
    found = star("when = [{ state = 'glance', equals = 'passive', inherit = true, tap = { cec = 'as' } }]")
    assert found.binding_for(None, PASSIVE) == Binding((AS,))
    assert found.binding_for(None, IDLE) is None


def test_a_hold_set_by_the_entry_brings_its_own_press_and_release():
    found = star(
        "global = { tap = { cec = 'volup' }, hold = { cec = 'voldown' }, press = { cec = 'on' }, "
        "release = { cec = 'mute' } }\n"
        "when = [{ state = 'glance', equals = 'passive', inherit = true, hold = { cec = 'as' } }]\n"
    )
    assert found.binding_for(None, PASSIVE) == Binding((VOLUP,), (AS,))


def test_a_tap_set_by_the_entry_replaces_the_tap_and_its_repeat():
    found = star(
        "global = { tap = { cec = 'volup' }, repeat = true }\n"
        "when = [{ state = 'glance', equals = 'passive', inherit = true, tap = { cec = 'as' } }]\n"
    )
    assert found.binding_for(None, PASSIVE) == Binding((AS,))


@pytest.mark.parametrize("slot", ["hold", "double"])
def test_a_repeating_tap_kept_from_the_button_stops_repeating_beside_a_hold_or_double(slot):
    found = star(
        "global = { tap = { cec = 'volup' }, repeat = true }\n"
        f"when = [{{ state = 'glance', equals = 'passive', inherit = true, {slot} = {{ cec = 'as' }} }}]\n"
    )
    assert found.binding_for(None, PASSIVE) == Binding((VOLUP,), **{slot: (AS,)})


def test_a_repeating_tap_kept_from_the_button_keeps_repeating_when_nothing_else_is_added():
    found = star(
        "global = { tap = { cec = 'volup' }, repeat = true }\n"
        "when = [{ state = 'glance', equals = 'passive', inherit = true, tap = { cec = 'as' }, "
        "repeat = true }]\n"
    )
    assert found.binding_for(None, PASSIVE) == Binding((AS,), repeat=True)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("1", ["buttons.star.when[0].inherit: must be true or false"]),
        ("'yes'", ["buttons.star.when[0].inherit: must be true or false"]),
    ],
)
def test_a_wrong_inherit_is_reported(value, expected):
    lines = f"when = [{{ state = 'glance', equals = 'passive', inherit = {value}, tap = {{ cec = 'as' }} }}]"
    assert errors_of(button(lines)) == expected


def test_an_inheriting_entry_still_needs_an_action():
    lines = "when = [{ state = 'glance', equals = 'passive', inherit = true }]"
    assert errors_of(button(lines)) == ["buttons.star.when[0]: needs tap, hold or double"]
