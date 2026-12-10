"""Overlay actions in the router: a `when` entry with `inherit = true` on Glance's `State`. While a
passive overlay shows, the gesture it sets runs instead of the button's own, the button's other
gestures stay, and each press runs exactly one action. Otherwise the button is as it always was."""

import pytest

from bigscreen_remote.actions import CecSpec
from tests.fakes import FakeStates
from tests.unit.router_helpers import Rig, key
from tests.unit.test_router_when import STATE

CYCLE, OFF, DISMISS = CecSpec("volup"), CecSpec("voldown"), CecSpec("as")


def lights(slot: str) -> str:
    return (
        STATE
        + "[buttons.lights]\nkey = 'KEY_COMPOSE'\n"
        + "global = { tap = { cec = 'volup' }, hold = { cec = 'voldown' } }\n"
        + f"when = [{{ state = 'glance', equals = 'passive', inherit = true, {slot} = {{ cec = 'as' }} }}]\n"
    )


def tap(rig, name="KEY_COMPOSE"):
    rig.press(name)
    rig.release(name)


def test_a_double_tap_dismisses_and_nothing_else_runs():
    rig = Rig(lights("double"), FakeStates(glance="passive"))
    tap(rig)
    rig.clock.advance(0.1)
    tap(rig)
    rig.clock.advance(1)
    assert rig.ran == [DISMISS]
    assert rig.sink.events == []


def test_with_an_overlay_on_a_double_tap_button_a_single_tap_still_cycles_after_the_wait():
    rig = Rig(lights("double"), FakeStates(glance="passive"))
    tap(rig)
    assert rig.ran == []
    rig.clock.advance(0.3)
    assert rig.ran == [CYCLE]


def test_with_an_overlay_on_a_double_tap_button_a_hold_still_does_the_hold():
    rig = Rig(lights("double"), FakeStates(glance="passive"))
    rig.press("KEY_COMPOSE")
    rig.clock.advance(0.6)
    rig.release("KEY_COMPOSE")
    rig.clock.advance(1)
    assert rig.ran == [OFF]


@pytest.mark.parametrize("shown", [None, "idle", "interactive", "fullscreen"])
def test_without_a_passive_overlay_the_button_does_what_it_always_did(shown):
    states = FakeStates() if shown is None else FakeStates(glance=shown)
    rig = Rig(lights("double"), states)
    tap(rig)
    assert rig.ran == [CYCLE], "no wait for a second press: the button has no double tap of its own"
    tap(rig)
    assert rig.ran == [CYCLE, CYCLE]
    rig.press("KEY_COMPOSE")
    rig.clock.advance(0.6)
    rig.release("KEY_COMPOSE")
    assert rig.ran == [CYCLE, CYCLE, OFF]


def test_a_tap_that_dismisses_leaves_the_hold_alone():
    rig = Rig(lights("tap"), FakeStates(glance="passive"))
    tap(rig)
    rig.press("KEY_COMPOSE")
    rig.clock.advance(0.6)
    rig.release("KEY_COMPOSE")
    assert rig.ran == [DISMISS, OFF]


def test_a_hold_that_dismisses_leaves_the_tap_alone():
    rig = Rig(lights("hold"), FakeStates(glance="passive"))
    tap(rig)
    rig.press("KEY_COMPOSE")
    rig.clock.advance(0.6)
    rig.release("KEY_COMPOSE")
    assert rig.ran == [CYCLE, DISMISS]


def test_the_overlay_going_away_between_two_taps_does_not_change_the_double_tap():
    states = FakeStates(glance="passive")
    rig = Rig(lights("double"), states)
    tap(rig)
    states.values["glance"] = "idle"
    rig.clock.advance(0.1)
    tap(rig)
    assert rig.ran == [DISMISS]


def test_a_navigation_key_with_a_hold_that_dismisses_is_passed_on_when_tapped():
    rig = Rig(
        STATE + "[buttons.back]\nkey = 'KEY_BACK'\n"
        "when = [{ state = 'glance', equals = 'passive', inherit = true, hold = { cec = 'as' } }]\n",
        FakeStates(glance="passive"),
    )
    tap(rig, "KEY_BACK")
    assert rig.ran == []
    back = key("KEY_BACK", 1).code
    assert rig.sink.events == [("press", back), ("release", back)], "a short press is Back, at its release"
    rig.press("KEY_BACK")
    rig.clock.advance(0.6)
    rig.release("KEY_BACK")
    assert rig.ran == [DISMISS]
