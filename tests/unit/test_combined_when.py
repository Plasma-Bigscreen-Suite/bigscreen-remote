"""The three kinds of `when` entry built together: `normal = true` (Back's routing), `inherit = true`
(the overlay actions) and `double`. Each press still runs exactly one thing."""

import pytest

from bigscreen_remote import back, config, keycodes
from bigscreen_remote.actions import CecSpec, DbusSpec
from bigscreen_remote.settings import overlay_action
from tests.fakes import FakeStates
from tests.unit.router_helpers import Rig, key
from tests.unit.test_config import errors_of
from tests.unit.test_router_back import ASSIST_BACK, FOCUS
from tests.unit.test_router_when import STATE
from tests.unit.test_settings import EXAMPLE
from tests.unit.test_settings import Rig as SettingsRig

AS, VOLUP, VOLDOWN = CecSpec("as"), CecSpec("volup"), CecSpec("voldown")
INFO = (
    STATE
    + "[buttons.info]\nkey = 'KEY_INFO'\n"
    + "global = { tap = { cec = 'volup' }, hold = { cec = 'voldown' } }\n"
    + "when = [\n"
    + "  { state = 'glance', in = ['interactive', 'fullscreen'], normal = true },\n"
    + "  { state = 'glance', equals = 'passive', inherit = true, double = { cec = 'as' } },\n"
    + "]\n"
)
DISMISS = DbusSpec(
    "org.bigscreen.Glance",
    "/org/bigscreen/Glance",
    "org.bigscreen.Glance",
    "Execute",
    "s",
    ('{"id": "{id}", "command": "dismiss"}',),
)


def tap(rig, name="KEY_INFO"):
    rig.press(name)
    rig.release(name)


# normal = true and inherit = true on one button


def test_with_a_passive_overlay_the_inherit_entry_applies():
    rig = Rig(INFO, FakeStates(glance="passive"))
    tap(rig)
    rig.clock.advance(0.1)
    tap(rig)
    assert rig.ran == [AS]
    tap(rig)
    rig.clock.advance(0.3)
    assert rig.ran == [AS, VOLUP], "a single press is still the button's own, after the wait"
    assert rig.sink.events == []


@pytest.mark.parametrize("shown", ["interactive", "fullscreen"])
def test_with_a_card_that_has_the_keyboard_the_normal_entry_wins_and_nothing_runs(shown):
    rig = Rig(INFO, FakeStates(glance=shown))
    tap(rig)
    rig.press("KEY_INFO")
    rig.clock.advance(0.6)
    rig.release("KEY_INFO")
    assert rig.ran == []
    assert rig.sink.events == [key("KEY_INFO", 1), key("KEY_INFO", 0)] * 2


def test_with_nothing_on_screen_the_button_is_its_own():
    rig = Rig(INFO, FakeStates(glance="idle"))
    tap(rig)
    assert rig.ran == [VOLUP]


# normal = true cannot have double, or inherit


@pytest.mark.parametrize("extra", ["double = { cec = 'as' }", "inherit = true", "inherit = false"])
def test_normal_with_double_or_inherit_is_a_clear_error(extra):
    lines = f"when = [{{ state = 'glance', equals = 'x', normal = true, {extra} }}]"
    assert errors_of(STATE + "[buttons.star]\nkey = 'KEY_F5'\n" + lines) == [
        "buttons.star.when[0]: normal = true leaves the key as it is; "
        "it takes no tap, hold, double, repeat, press, release or inherit"
    ]


def test_a_wrong_inherit_beside_normal_is_reported_too():
    lines = "when = [{ state = 'glance', equals = 'x', normal = true, inherit = 1 }]"
    assert errors_of(STATE + "[buttons.star]\nkey = 'KEY_F5'\n" + lines) == [
        "buttons.star.when[0].inherit: must be true or false",
        "buttons.star.when[0]: normal = true leaves the key as it is; "
        "it takes no tap, hold, double, repeat, press, release or inherit",
    ]


# Back: Hold -> Dismiss the overlay, and Back's routing, from the settings app


@pytest.fixture
def settings(tmp_path):
    return SettingsRig(tmp_path, EXAMPLE)


def overlay(rig, slot, action):
    return rig.apply(op="set_overlay", button="back", key="KEY_BACK", slot=slot, action=action)


def routing(rig, enabled):
    return rig.apply(op="set_back_routing", enabled=enabled)


HOLD_ENTRY = {"state": "glance", "equals": "passive", "inherit": True, "hold": overlay_action("dismiss")}


@pytest.mark.parametrize("overlay_first", [True, False])
def test_the_overlay_hold_and_the_routing_go_together_in_either_order(settings, overlay_first):
    steps = [lambda: overlay(settings, "hold", "dismiss"), lambda: routing(settings, True)]
    for step in steps if overlay_first else reversed(steps):
        assert step() == ""
    data = settings.data()
    assert data["buttons"]["back"]["when"] == [*back.ENTRIES, HOLD_ENTRY]
    assert data["state"] == back.STATES
    state = settings.settings.state()
    assert state["back_routing"] == {"enabled": True, "problem": ""}
    assert settings.button("back")["overlay"]["hold"]["id"] == "dismiss"


def test_switching_the_routing_off_keeps_the_overlay_hold_and_its_state(settings):
    overlay(settings, "hold", "dismiss")
    routing(settings, True)
    assert routing(settings, False) == ""
    data = settings.data()
    assert data["buttons"]["back"]["when"] == [HOLD_ENTRY]
    assert data["state"] == {"glance": back.STATES["glance"]}
    assert settings.settings.state()["back_routing"] == {"enabled": False, "problem": ""}


def test_taking_the_overlay_hold_off_keeps_the_routing(settings):
    routing(settings, True)
    overlay(settings, "hold", "dismiss")
    assert overlay(settings, "hold", None) == ""
    assert settings.data()["buttons"]["back"]["when"] == back.ENTRIES
    assert settings.settings.state()["back_routing"]["enabled"] is True
    assert routing(settings, False) == ""
    assert "back" not in settings.data()["buttons"]


@pytest.mark.parametrize("slot", ["tap", "double"])
def test_backs_press_and_press_twice_stay_refused_with_the_routing_on(settings, slot):
    routing(settings, True)
    before = settings.path.read_text()
    assert overlay(settings, slot, "dismiss") in (
        "the plain press of this button cannot be changed; set what holding it does",
        "this button moves around the screen and cannot wait for a second press",
    )
    assert settings.path.read_text() == before


def test_a_hand_written_passive_entry_on_back_still_stops_the_routing(tmp_path):
    entry = "{ state = 'glance', equals = 'passive', hold = { cec = 'as' } }"
    text = EXAMPLE + STATE + f"[buttons.back]\nkey = 'KEY_BACK'\nwhen = [{entry}]\n"
    rig = SettingsRig(tmp_path, text)
    assert routing(rig, True) == "Back already has its own entry for glance in config.toml; change it there"


# What Back then does: one action per press


@pytest.fixture
def both(settings):
    overlay(settings, "hold", "dismiss")
    routing(settings, True)
    return settings.path.read_text()


def back_rig(text, previous_app=None, **values):
    made = Rig(text, FakeStates(**values))
    made.apps.previous_app = previous_app
    return made


def hold(rig):
    rig.press("KEY_BACK")
    rig.clock.advance(0.6)
    rig.release("KEY_BACK")


def test_with_only_a_passive_overlay_holding_back_dismisses_it_and_a_short_back_is_back(both):
    rig = back_rig(both, glance="passive", assist_presented="false", previous_app="false")
    hold(rig)
    assert rig.ran == [DISMISS]
    tap(rig, "KEY_BACK")
    code = keycodes.code("KEY_BACK")
    assert rig.sink.events == [("press", code), ("release", code)]
    assert rig.ran == [DISMISS]


def test_with_the_assistant_on_screen_the_routing_comes_first(both):
    rig = back_rig(both, glance="passive", assist_presented="true")
    hold(rig)
    assert rig.ran == [ASSIST_BACK], "the assistant's back, once, and no dismiss"
    assert rig.sink.events == []


def test_on_the_home_screen_with_an_app_to_go_back_to_the_routing_comes_first(both):
    rig = back_rig(both, previous_app="true", glance="passive", assist_presented="false")
    tap(rig, "KEY_BACK")
    assert rig.ran == [FOCUS]


@pytest.mark.parametrize("shown", ["interactive", "fullscreen"])
def test_a_card_with_the_keyboard_gets_back_and_holding_dismisses_nothing(both, shown):
    rig = back_rig(both, glance=shown, assist_presented="true")
    hold(rig)
    assert rig.ran == []
    assert rig.sink.events == [key("KEY_BACK", 1), key("KEY_BACK", 0)]


def test_the_config_both_write_is_one_the_daemon_takes(both):
    (button,) = [b for b in config.parse(both).buttons.values() if b.name == "back"]
    assert len(button.when) == 4
