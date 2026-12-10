"""Back's routing (README, "Back"): one action per press, the first entry that holds wins."""

import logging

import pytest

from bigscreen_remote import back
from bigscreen_remote.actions import DbusSpec, FocusSpec
from bigscreen_remote.config import parse
from bigscreen_remote.tomlwriter import dumps
from tests.fakes import FakeStates
from tests.unit.router_helpers import Rig, key, syn

ROUTING = dumps(
    {"state": back.STATES, "buttons": {"back": {"key": back.KEY, "when": back.ENTRIES}}}, inline_depth=4
)
ASSIST_BACK = DbusSpec(
    "org.bigscreen.Assist",
    "/org/bigscreen/Assist",
    "org.bigscreen.Assist",
    "Execute",
    "s",
    ('{"id": "{id}", "command": "back"}',),
)
FOCUS = FocusSpec("previous")
FORWARDED = [key("KEY_BACK", 1), key("KEY_BACK", 0)]


def rig(previous_app=None, **values):
    states = FakeStates(**values)
    made = Rig(ROUTING, states)
    made.apps.previous_app = previous_app
    return made, states


def back_tap(made):
    made.press("KEY_BACK")
    made.release("KEY_BACK")


@pytest.mark.parametrize("glance", ["interactive", "fullscreen"])
def test_1_a_glance_card_with_the_keyboard_gets_back_as_the_key_and_nothing_else(glance):
    made, _ = rig(previous_app="true", glance=glance, assist_presented="true")
    back_tap(made)
    assert made.sink.events == FORWARDED
    assert made.ran == []


def test_2_the_assistant_on_screen_gets_its_back_command_and_not_the_key():
    made, _ = rig(previous_app="true", glance="passive", assist_presented="true")
    back_tap(made)
    assert made.actions.ran == [(ASSIST_BACK, "back")]
    assert made.sink.events == []


def test_3_on_the_home_screen_over_an_app_back_brings_the_app_back():
    made, _ = rig(previous_app="true", glance="idle", assist_presented="false")
    back_tap(made)
    assert made.actions.ran == [(FOCUS, "back")]
    assert made.sink.events == []


@pytest.mark.parametrize(
    ("previous_app", "values"),
    [
        ("false", {"glance": "idle", "assist_presented": "false"}),  # the home screen alone
        (None, {}),  # nothing known: no Glance, no Assist, no KWin
        ("false", {"glance": "passive"}),
        ("false", {"assist_presented": "False"}),  # values are compared exactly
    ],
)
def test_4_otherwise_back_is_the_key_as_normal(previous_app, values):
    made, _ = rig(previous_app=previous_app, **values)
    back_tap(made)
    assert made.sink.events == FORWARDED
    assert made.ran == []


def test_exactly_one_action_for_each_press_and_held_back_runs_it_once():
    made, _ = rig(assist_presented="true")
    made.press("KEY_BACK")
    for _ in range(5):
        made.repeat("KEY_BACK")
    made.clock.advance(2)
    made.release("KEY_BACK")
    assert made.ran == [ASSIST_BACK]
    assert made.sink.events == []


def test_a_forwarded_back_is_released_once_whatever_changes_before_its_release():
    made, states = rig(glance="interactive")
    made.press("KEY_BACK")
    made.repeat("KEY_BACK")
    states.values.update(glance="idle", assist_presented="true")
    made.apps.previous_app = "true"
    made.release("KEY_BACK")
    assert made.sink.events == [key("KEY_BACK", 1), key("KEY_BACK", 2), key("KEY_BACK", 0)]
    assert made.ran == []


def test_a_back_that_went_to_the_assistant_is_not_released_to_the_app_when_it_goes_away():
    made, states = rig(assist_presented="true")
    made.press("KEY_BACK")
    states.values.clear()
    made.release("KEY_BACK")
    assert made.sink.events == []
    assert made.ran == [ASSIST_BACK]


def test_letting_go_of_everything_releases_a_forwarded_back_once():
    made, _ = rig(glance="fullscreen")
    made.press("KEY_BACK")
    made.router.release_all()
    made.release("KEY_BACK")
    assert made.sink.events == [key("KEY_BACK", 1), key("KEY_BACK", 0), syn()]


def test_a_tracker_that_cannot_say_leaves_back_as_normal(caplog):
    class Broken:
        active_app = None

        @property
        def previous_app(self):
            raise RuntimeError("gone")

    made, _ = rig()
    made.router.apps = Broken()
    with caplog.at_level(logging.ERROR):
        back_tap(made)
    assert made.sink.events == FORWARDED
    assert "Reading the state previous_app failed" in caplog.text


def test_a_state_table_called_previous_app_is_read_from_the_bus_not_from_kwin():
    text = (
        "[state.previous_app]\nservice = 'org.example.A'\npath = '/a'\ninterface = 'org.example.A'\n"
        "property = 'P'\n[buttons.back]\nkey = 'KEY_BACK'\n"
        "when = [{ state = 'previous_app', equals = 'true', tap = { focus = 'previous' } }]\n"
    )
    states = FakeStates()
    made = Rig(text, states)
    made.apps.previous_app = "true"
    back_tap(made)
    assert made.sink.events == FORWARDED
    states.values["previous_app"] = "true"
    back_tap(made)
    assert made.ran == [FOCUS]


def test_the_routing_is_a_config_the_daemon_takes():
    config = parse(ROUTING)
    (button,) = config.buttons.values()
    assert [condition.state for condition in button.when] == ["glance", "assist_presented", "previous_app"]
