"""A double tap: two short presses of one button within `double_ms`. It runs only its own action;
the single tap of that button waits until it is known that no second press comes."""

from bigscreen_remote.actions import CecSpec
from bigscreen_remote.config import parse
from tests.fakes import FakeStates
from tests.unit.router_helpers import K, Rig, key

BOTH = "[buttons.a]\nkey = 'KEY_F5'\nglobal = { tap = { cec = 'as' }, double = { cec = 'mute' } }"
ONLY = "[buttons.a]\nkey = 'KEY_F5'\nglobal = { double = { cec = 'mute' } }"
ALL = (
    "[buttons.a]\nkey = 'KEY_F5'\n"
    "global = { tap = { cec = 'as' }, double = { cec = 'mute' }, hold = { cec = 'volup' },"
    " press = { cec = 'voldown' }, release = { cec = 'standby' } }"
)
OTHER = BOTH + "\n[buttons.b]\nkey = 'KEY_F6'\nglobal = { tap = { cec = 'volup' } }"
AS, MUTE, VOLUP, VOLDOWN, STANDBY = (CecSpec(name) for name in ("as", "mute", "volup", "voldown", "standby"))


def tap(rig: Rig, name: str = "KEY_F5") -> None:
    rig.press(name)
    rig.release(name)


def test_a_single_tap_runs_once_it_is_known_to_be_single():
    rig = Rig(BOTH)
    tap(rig)
    assert rig.ran == []
    rig.clock.advance(0.299)
    assert rig.ran == []
    rig.clock.advance(0.002)
    assert rig.ran == [AS]
    rig.clock.advance(5)
    assert rig.ran == [AS]
    assert rig.sink.events == []


def test_a_double_tap_runs_only_its_own_action_and_exactly_once():
    rig = Rig(BOTH)
    tap(rig)
    rig.clock.advance(0.2)
    rig.press("KEY_F5")
    assert rig.actions.ran == [(MUTE, "a")]  # at the second press, without waiting for its release
    rig.release("KEY_F5")
    rig.clock.advance(5)
    assert rig.ran == [MUTE]
    assert rig.sink.events == []
    assert rig.clock.pending == 0


def test_the_wait_comes_from_the_config():
    rig = Rig("[timing]\ndouble_ms = 500\n" + BOTH)
    tap(rig)
    rig.clock.advance(0.45)
    tap(rig)
    assert rig.ran == [MUTE]


def test_a_second_press_after_the_wait_is_a_new_single_tap():
    rig = Rig(BOTH)
    tap(rig)
    rig.clock.advance(0.4)
    tap(rig)
    rig.clock.advance(0.4)
    assert rig.ran == [AS, AS]


def test_three_quick_taps_are_a_double_tap_and_then_a_single_one():
    rig = Rig(BOTH)
    tap(rig)
    tap(rig)
    tap(rig)
    rig.clock.advance(1)
    assert rig.ran == [MUTE, AS]


def test_a_button_with_only_a_double_tap_keeps_its_normal_single_press():
    rig = Rig(ONLY)
    tap(rig)
    assert rig.sink.events == []
    rig.clock.advance(0.3)
    assert rig.sink.events == [("press", K("KEY_F5")), ("release", K("KEY_F5"))]
    assert rig.ran == []
    tap(rig)
    tap(rig)
    rig.clock.advance(1)
    assert rig.ran == [MUTE]
    assert len(rig.sink.events) == 2  # nothing more was sent


def test_another_button_pressed_meanwhile_lets_the_single_tap_run_first():
    rig = Rig(OTHER)
    tap(rig)
    rig.press("KEY_F6")
    assert rig.ran == [AS, VOLUP]
    rig.clock.advance(1)
    assert rig.ran == [AS, VOLUP]


def test_the_same_key_of_another_device_is_not_a_second_tap():
    rig = Rig(BOTH)
    rig.send(key("KEY_F5", 1, "one"), key("KEY_F5", 0, "one"))
    rig.send(key("KEY_F5", 1, "two"))
    assert rig.ran == [AS]


def test_with_a_hold_the_first_press_still_gets_ready_and_a_hold_is_still_a_hold():
    rig = Rig(ALL)
    rig.press("KEY_F5")
    assert rig.ran == [VOLDOWN]  # as it goes down
    rig.release("KEY_F5")
    rig.clock.advance(0.1)
    rig.press("KEY_F5")
    assert rig.ran == [VOLDOWN, MUTE]  # the second press is the double tap: nothing else runs
    rig.clock.advance(2)
    rig.release("KEY_F5")
    assert rig.ran == [VOLDOWN, MUTE]
    # A hold from the start is a hold, with its release.
    rig.press("KEY_F5")
    rig.clock.advance(0.6)
    rig.release("KEY_F5")
    rig.clock.advance(1)
    assert rig.ran == [VOLDOWN, MUTE, VOLDOWN, VOLUP, STANDBY]


def test_a_new_config_forgets_a_tap_that_was_waiting():
    rig = Rig(BOTH)
    tap(rig)
    rig.router.release_all()
    rig.clock.advance(1)
    assert rig.ran == []
    assert rig.clock.pending == 0


def test_a_button_without_a_double_tap_is_as_quick_as_before():
    rig = Rig("[buttons.a]\nkey = 'KEY_F5'\nglobal = { tap = { cec = 'as' } }")
    rig.press("KEY_F5")
    assert rig.ran == [AS]


def test_the_second_press_keeps_the_binding_of_the_first_even_if_the_app_changed():
    """Decided at the first press: a focus change between the two presses changes nothing."""
    rig = Rig(
        "[buttons.a]\nkey = 'KEY_F5'\n"
        "apps.'org.kde.dolphin' = { tap = { cec = 'as' }, double = { cec = 'mute' } }\n"
        "default = { tap = { cec = 'volup' } }\n"
    )
    rig.apps.active_app = "org.kde.dolphin"
    tap(rig)
    rig.apps.active_app = "kodi"
    tap(rig)
    rig.clock.advance(1)
    assert rig.ran == [MUTE]
    # And a single tap that waited runs the first press's tap, not the new app's.
    rig.apps.active_app = "org.kde.dolphin"
    tap(rig)
    rig.apps.active_app = "kodi"
    rig.clock.advance(1)
    assert rig.ran == [MUTE, AS]


def test_a_double_tap_in_a_when_entry():
    states = FakeStates(glance="idle")
    rig = Rig(
        "[state.glance]\nservice = 'org.bigscreen.Glance'\npath = '/org/bigscreen/Glance'\n"
        "interface = 'org.bigscreen.Glance'\nproperty = 'State'\n"
        "[buttons.a]\nkey = 'KEY_F5'\n"
        "when = [{ state = 'glance', equals = 'idle', tap = { cec = 'as' }, double = { cec = 'mute' } }]\n"
        "global = { tap = { cec = 'volup' } }\n",
        states,
    )
    tap(rig)
    states.values["glance"] = "passive"  # the second press still belongs to the first one's entry
    tap(rig)
    rig.clock.advance(1)
    assert rig.ran == [MUTE]
    tap(rig)
    assert rig.ran == [MUTE, VOLUP]  # outside the entry: no double tap, so no wait


def test_a_second_press_while_the_tv_is_being_woken_is_swallowed_after_the_first_runs():
    rig = Rig(BOTH)
    tap(rig)
    rig.tv.gate_result = True
    tap(rig)
    rig.clock.advance(1)
    assert rig.ran == [AS]
    assert rig.sink.events == []
    assert rig.clock.pending == 0


def test_the_wake_rule_is_asked_for_the_second_press_too():
    rig = Rig(BOTH)
    tap(rig)
    calls = rig.tv.gate_calls
    rig.press("KEY_F5")
    assert rig.tv.gate_calls == calls + 1
    assert rig.ran == [MUTE]


def test_a_second_press_that_is_being_captured_is_captured_and_the_first_is_a_single_tap():
    rig = Rig(BOTH)
    names = []
    tap(rig)
    rig.router.capture(names.append)
    tap(rig)
    rig.clock.advance(1)
    assert names == ["KEY_F5"]
    assert rig.ran == [AS]


def test_a_tap_waiting_while_the_config_changes_is_forgotten_and_the_new_config_applies():
    rig = Rig(BOTH)
    tap(rig)
    rig.router.set_config(parse("[buttons.a]\nkey = 'KEY_F5'\nglobal = { tap = { cec = 'volup' } }"))
    rig.press("KEY_F5")
    rig.clock.advance(1)
    assert rig.ran == [VOLUP]


def test_a_released_key_of_another_button_does_not_end_the_wait():
    rig = Rig(OTHER)
    rig.press("KEY_F6")
    tap(rig)
    rig.release("KEY_F6")  # let go after the first tap of a: no second press of anything
    rig.press("KEY_F5")
    assert rig.ran == [VOLUP, MUTE]
