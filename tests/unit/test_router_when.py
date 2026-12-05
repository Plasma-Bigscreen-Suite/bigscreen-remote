"""A button's `when` list in the router: decided at press, held until release."""

import logging

import pytest

from bigscreen_remote.actions import CecSpec
from tests.fakes import FakeStates
from tests.unit.router_helpers import Rig, key

STATE = """
[state.glance]
service = "org.bigscreen.Glance"
path = "/org/bigscreen/Glance"
interface = "org.bigscreen.Glance"
property = "State"
"""
INFO = (
    STATE
    + """
[buttons.info]
key = 'KEY_INFO'
when = [
    { state = 'glance', equals = 'passive', tap = { cec = 'as' } },
    { state = 'glance', equals = 'fullscreen', tap = { cec = 'mute' } },
]
"""
)
WITH_GLOBAL = INFO + "global = { tap = { cec = 'volup' } }\n"
HOLD = (
    STATE
    + """
[buttons.info]
key = 'KEY_INFO'
when = [{ state = 'glance', equals = 'passive', tap = { cec = 'as' }, hold = { cec = 'mute' } }]
"""
)
AS, MUTE, VOLUP = CecSpec("as"), CecSpec("mute"), CecSpec("volup")


def test_with_nothing_on_screen_the_key_is_passed_on_as_before():
    states = FakeStates()
    rig = Rig(INFO, states)
    rig.press("KEY_INFO")
    rig.release("KEY_INFO")
    assert rig.ran == []
    assert rig.sink.events == [key("KEY_INFO", 1), key("KEY_INFO", 0)]
    states.values["glance"] = "idle"
    rig.press("KEY_INFO")
    rig.release("KEY_INFO")
    assert rig.ran == []
    assert len(rig.sink.events) == 4


def test_the_entry_for_the_current_state_runs():
    states = FakeStates(glance="passive")
    rig = Rig(INFO, states)
    rig.press("KEY_INFO")
    rig.release("KEY_INFO")
    states.values["glance"] = "fullscreen"
    rig.press("KEY_INFO")
    rig.release("KEY_INFO")
    assert rig.actions.ran == [(AS, "info"), (MUTE, "info")]
    assert rig.sink.events == []


def test_when_comes_before_global_which_applies_otherwise():
    states = FakeStates()
    rig = Rig(WITH_GLOBAL, states)
    rig.press("KEY_INFO")
    rig.release("KEY_INFO")
    states.values["glance"] = "passive"
    rig.press("KEY_INFO")
    rig.release("KEY_INFO")
    assert rig.ran == [VOLUP, AS]


def test_when_comes_before_the_focused_apps_binding():
    states = FakeStates(glance="passive")
    rig = Rig(
        STATE + "[buttons.info]\nkey = 'KEY_INFO'\n"
        "when = [{ state = 'glance', equals = 'passive', tap = { cec = 'as' } }]\n"
        "apps.'org.kde.dolphin' = { tap = { cec = 'volup' } }\n",
        states,
    )
    rig.apps.active_app = "org.kde.dolphin"
    rig.press("KEY_INFO")
    states.values.clear()
    rig.press("KEY_INFO")
    assert rig.ran == [AS, VOLUP]


def test_the_decision_made_at_press_holds_until_release():
    states = FakeStates(glance="passive")
    rig = Rig(HOLD, states)
    rig.press("KEY_INFO")
    states.values.clear()  # the overlay goes away while the button is down
    rig.release("KEY_INFO")
    assert rig.ran == [AS], "the short press still runs the entry's tap"
    assert rig.sink.events == [], "and nothing reaches the app underneath"


def test_a_press_that_began_with_nothing_on_screen_is_passed_on_until_release():
    states = FakeStates()
    rig = Rig(HOLD, states)
    rig.press("KEY_INFO")
    states.values["glance"] = "passive"
    rig.clock.advance(1.0)
    rig.release("KEY_INFO")
    assert rig.ran == []
    assert rig.sink.events == [key("KEY_INFO", 1), key("KEY_INFO", 0)]


def test_hold_in_a_when_entry_fires_after_hold_ms():
    rig = Rig(HOLD, FakeStates(glance="passive"))
    rig.press("KEY_INFO")
    rig.clock.advance(0.6)
    rig.release("KEY_INFO")
    assert rig.ran == [MUTE]


def test_a_state_that_cannot_be_read_matches_nothing(caplog):
    states = FakeStates(glance="passive")
    states.error = RuntimeError("cache broken")
    rig = Rig(WITH_GLOBAL, states)
    with caplog.at_level(logging.ERROR):
        rig.press("KEY_INFO")
    assert rig.ran == [VOLUP]
    assert "Reading the state glance failed" in caplog.text


def test_without_a_state_source_no_entry_holds():
    rig = Rig(WITH_GLOBAL)
    rig.press("KEY_INFO")
    assert rig.ran == [VOLUP]


def test_the_wake_rule_still_comes_first():
    rig = Rig(INFO, FakeStates(glance="passive"))
    rig.tv.gate_result = True
    rig.press("KEY_INFO")
    rig.release("KEY_INFO")
    assert rig.ran == []
    assert rig.sink.events == []


@pytest.mark.parametrize("value", ["passive", "interactive", "fullscreen"])
def test_back_is_passed_on_whatever_glance_shows(value):
    """Glance handles Back itself while it has the keyboard; the remote only passes the key on."""
    rig = Rig(INFO, FakeStates(glance=value))
    rig.press("KEY_BACK")
    rig.release("KEY_BACK")
    assert rig.ran == []
    assert rig.sink.events == [key("KEY_BACK", 1), key("KEY_BACK", 0)]
