"""The overlay actions in the settings app: "Dismiss the overlay" and "Expand the overlay" on a
button's press, press twice or hold, only while Glance shows a passive overlay. They are written
as one `when` entry with `inherit = true`, so the button keeps everything else it does."""

import tomllib

import pytest

from bigscreen_remote import config, keycodes
from bigscreen_remote.actions import DbusSpec
from bigscreen_remote.settings import GLANCE_STATE, overlay_action
from tests.unit.test_settings import EXAMPLE, PLAY, Rig

STATE_TOML = """
[state.glance]
service = "org.bigscreen.Glance"
path = "/org/bigscreen/Glance"
interface = "org.bigscreen.Glance"
property = "State"
"""
LIGHTS = keycodes.code("KEY_COMPOSE")


def overlay(rig, button, slot, action, **extra):
    return rig.apply(op="set_overlay", button=button, slot=slot, action=action, **extra)


def daemon(rig):
    return config.parse(rig.path.read_text())


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


def test_the_two_actions_are_glance_execute_calls():
    assert overlay_action("dismiss") == {
        "dbus": {
            "service": "org.bigscreen.Glance",
            "path": "/org/bigscreen/Glance",
            "interface": "org.bigscreen.Glance",
            "method": "Execute",
            "args": ['{"id": "{id}", "command": "dismiss"}'],
        }
    }
    assert overlay_action("expand")["dbus"]["args"] == ['{"id": "{id}", "command": "expand"}']


def test_state_offers_the_two_actions_and_shows_none_set(rig):
    state = rig.settings.state()
    assert state["overlay_actions"] == [
        {"id": "dismiss", "name": "Dismiss the overlay"},
        {"id": "expand", "name": "Expand the overlay"},
    ]
    assert rig.button("lights")["overlay"] == {"tap": None, "double": None, "hold": None}


def test_press_twice_dismisses_while_the_button_keeps_its_own_actions(rig):
    assert overlay(rig, "lights", "double", "dismiss") == ""
    data = rig.data()
    assert data["state"]["glance"] == GLANCE_STATE
    assert data["buttons"]["lights"]["global"] == tomllib.loads(EXAMPLE)["buttons"]["lights"]["global"]
    assert data["buttons"]["lights"]["when"] == [
        {"state": "glance", "equals": "passive", "inherit": True, "double": overlay_action("dismiss")}
    ]
    lights = daemon(rig).buttons[LIGHTS]
    shown = lights.binding_for(None, lambda name: "passive")
    assert (shown.tap, shown.hold) == (lights.global_.tap, lights.global_.hold)
    (spec,) = shown.double
    assert isinstance(spec, DbusSpec) and spec.args == ('{"id": "{id}", "command": "dismiss"}',)
    assert lights.binding_for(None, lambda name: "idle") == lights.global_
    assert rig.reloads == 1


def test_state_shows_what_is_set_and_does_not_count_it_as_written_by_hand(rig):
    overlay(rig, "lights", "double", "dismiss")
    overlay(rig, "lights", "hold", "expand")
    button = rig.button("lights")
    assert button["overlay"] == {
        "tap": None,
        "double": {"id": "dismiss", "label": "Dismiss the overlay"},
        "hold": {"id": "expand", "label": "Expand the overlay"},
    }
    assert button["when"] == 0
    assert rig.data()["buttons"]["lights"]["when"] == [
        {
            "state": "glance",
            "equals": "passive",
            "inherit": True,
            "double": overlay_action("dismiss"),
            "hold": overlay_action("expand"),
        }
    ]


def test_choosing_again_replaces_and_none_takes_it_off(rig):
    overlay(rig, "lights", "tap", "dismiss")
    assert overlay(rig, "lights", "tap", "expand") == ""
    assert rig.button("lights")["overlay"]["tap"]["id"] == "expand"
    assert overlay(rig, "lights", "tap", None) == ""
    data = rig.data()
    assert "when" not in data["buttons"]["lights"]
    # The state table stays: other entries, written by hand, may test it.
    assert data["state"]["glance"] == GLANCE_STATE
    assert rig.button("lights")["overlay"] == {"tap": None, "double": None, "hold": None}


def test_taking_off_what_is_not_set_changes_nothing_but_is_fine(rig):
    assert overlay(rig, "lights", "hold", None) == ""
    assert "when" not in rig.data()["buttons"]["lights"]


def test_a_new_button_can_have_only_an_overlay_action(rig):
    assert overlay(rig, "info", "tap", "dismiss", key="KEY_INFO") == ""
    data = rig.data()
    assert data["buttons"]["info"] == {
        "key": "KEY_INFO",
        "when": [{"state": "glance", "equals": "passive", "inherit": True, "tap": overlay_action("dismiss")}],
    }
    info = daemon(rig).buttons[keycodes.code("KEY_INFO")]
    assert info.binding_for(None, lambda name: "idle") is None, "with no overlay the key is passed on"
    # Like any button with only a `when` list, it can be given an action of its own after.
    assert [scope["scope"] for scope in rig.button("info")["scopes"]] == ["default"]
    assert rig.set("info", "default", "hold", PLAY) == ""
    assert rig.data()["buttons"]["info"]["default"] == {"hold": {"keys": ["KEY_PLAYPAUSE"]}}


def test_taking_off_the_only_overlay_action_of_a_button_removes_the_button(rig):
    overlay(rig, "info", "tap", "dismiss", key="KEY_INFO")
    assert overlay(rig, "info", "tap", None) == ""
    assert "info" not in rig.data()["buttons"]


def test_taking_off_from_a_button_that_does_not_exist_changes_nothing(rig):
    before = rig.data()
    assert overlay(rig, "info", "tap", None) == ""
    assert rig.data() == before


def test_a_new_button_needs_its_key(rig):
    assert (
        overlay(rig, "info", "tap", "dismiss")
        == "key: press the button on the remote first, so its key is known"
    )


@pytest.mark.parametrize("slot", ["tap", "double"])
def test_a_navigation_key_refuses_press_and_press_twice(rig, slot):
    expected = {
        "tap": "the plain press of this button cannot be changed; set what holding it does",
        "double": "this button moves around the screen and cannot wait for a second press",
    }[slot]
    assert overlay(rig, "back", slot, "dismiss", key="KEY_BACK") == expected
    assert "back" not in rig.data()["buttons"]


def test_a_navigation_key_can_dismiss_on_hold_and_its_press_stays_the_key(rig):
    assert overlay(rig, "back", "hold", "dismiss", key="KEY_BACK") == ""
    back = daemon(rig).buttons[keycodes.code("KEY_BACK")]
    binding = back.binding_for(None, lambda name: "passive")
    assert binding.tap == () and len(binding.hold) == 1
    assert back.binding_for(None, lambda name: "idle") is None
    assert rig.button("back")["scopes"][0]["tap"]["label"] == "Works as normal"


@pytest.mark.parametrize(
    "command,expected",
    [
        ({"slot": "press", "action": "dismiss"}, 'slot: must be "tap", "double" or "hold"'),
        ({"slot": "tap", "action": "close"}, 'action: must be "dismiss", "expand" or none'),
        ({"slot": "tap"}, "action: is missing"),
        ({"action": "dismiss"}, "slot: is missing"),
    ],
)
def test_a_wrong_command_is_refused(rig, command, expected):
    before = rig.path.read_text()
    assert rig.apply(op="set_overlay", button="lights", **command) == expected
    assert rig.path.read_text() == before


def test_an_empty_name_is_refused(rig):
    assert overlay(rig, " ", "tap", "dismiss", key="KEY_INFO") == "button: give the button a name"


def test_a_state_glance_written_by_hand_for_the_same_property_is_used(tmp_path):
    rig = Rig(tmp_path, EXAMPLE + STATE_TOML)
    assert overlay(rig, "lights", "tap", "dismiss") == ""
    assert rig.data()["state"] == {"glance": GLANCE_STATE}


def test_a_state_glance_for_another_property_is_refused(tmp_path):
    text = EXAMPLE + STATE_TOML.replace('property = "State"', 'property = "Mode"')
    rig = Rig(tmp_path, text)
    assert overlay(rig, "lights", "tap", "dismiss") == (
        "[state.glance] in config.toml reads something other than Glance's State; "
        "rename that table in the file first"
    )
    assert rig.path.read_text() == text


@pytest.mark.parametrize("test", ["equals = 'passive'", "in = ['fullscreen', 'passive']"])
def test_a_hand_written_entry_for_a_passive_overlay_is_not_overruled(tmp_path, test):
    entry = f"{{ state = 'glance', {test}, tap = {{ cec = 'as' }} }}"
    text = EXAMPLE + STATE_TOML + f"[buttons.info]\nkey = 'KEY_INFO'\nwhen = [{entry}]\n"
    rig = Rig(tmp_path, text)
    assert overlay(rig, "info", "hold", "dismiss") == (
        "config.toml already says what this button does while an overlay is on screen; change it there"
    )
    assert rig.path.read_text() == text


def test_hand_written_entries_for_other_states_are_kept_before_it(tmp_path):
    entry = "{ state = 'glance', equals = 'fullscreen', tap = { cec = 'mute' } }"
    assist = STATE_TOML.replace("glance", "assist").replace("Glance", "Assist")
    other = "{ state = 'assist', equals = 'passive', tap = { cec = 'as' } }"
    text = EXAMPLE + STATE_TOML + assist + f"[buttons.info]\nkey = 'KEY_INFO'\nwhen = [{entry}, {other}]\n"
    rig = Rig(tmp_path, text)
    assert overlay(rig, "info", "tap", "expand") == ""
    when = rig.data()["buttons"]["info"]["when"]
    assert when[0] == {"state": "glance", "equals": "fullscreen", "tap": {"cec": "mute"}}
    assert when[1] == {"state": "assist", "equals": "passive", "tap": {"cec": "as"}}
    assert when[2]["tap"] == overlay_action("expand")
    assert rig.button("info")["when"] == 2
    assert overlay(rig, "info", "tap", None) == ""
    assert rig.data()["buttons"]["info"]["when"] == when[:2]


@pytest.mark.parametrize(
    "entry",
    [
        # Not the app's own: something else in it, or another test, or no inherit.
        "{ state = 'glance', equals = 'passive', inherit = true, tap = { cec = 'as' } }",
        "{ state = 'glance', equals = 'passive', tap = ACTION }",
        "{ state = 'glance', equals = 'passive', inherit = true, tap = ACTION, repeat = true }",
        "{ state = 'glance', in = ['passive'], inherit = true, tap = ACTION }",
    ],
)
def test_an_entry_the_app_did_not_write_counts_as_written_by_hand(tmp_path, entry):
    action = '{ dbus = { service = "org.bigscreen.Glance", path = "/org/bigscreen/Glance", '
    action += 'interface = "org.bigscreen.Glance", method = "Execute", args = [\'{"id": "{id}", '
    action += '"command": "dismiss"}\'] } }'
    text = (
        EXAMPLE
        + STATE_TOML
        + f"[buttons.info]\nkey = 'KEY_INFO'\nwhen = [{entry.replace('ACTION', action)}]\n"
    )
    config.parse(text)
    rig = Rig(tmp_path, text)
    button = rig.button("info")
    assert button["overlay"] == {"tap": None, "double": None, "hold": None}
    assert button["when"] == 1


def test_a_hand_written_file_with_odd_shapes_still_shows(tmp_path):
    # Not a config the daemon takes, but the app still shows it rather than fail.
    text = EXAMPLE + "[buttons.odd]\nkey = 'KEY_F9'\nwhen = ['glance', { state = 3 }]\n"
    rig = Rig(tmp_path, text)
    button = rig.button("odd")
    assert button["overlay"] == {"tap": None, "double": None, "hold": None}
    assert button["when"] == 2
