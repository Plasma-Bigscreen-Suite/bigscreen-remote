"""The settings app keeps what it does not edit: dbus actions, [state.NAME] and `when` lists."""

import tomllib

from bigscreen_remote import config, presets
from bigscreen_remote.settings import MARKER
from tests.unit.test_settings import EXAMPLE, PLAY, Rig

GLANCE = (
    "service = 'org.bigscreen.Glance', path = '/org/bigscreen/Glance', interface = 'org.bigscreen.Glance'"
)
EXPAND = (
    f'{{ dbus = {{ {GLANCE}, method = \'Execute\', args = [\'{{"id": "{{id}}", "command": "expand"}}\'] }} }}'
)
ODD = f"{{ dbus = {{ {GLANCE}, method = 'Poke', args = ['a', 7, 5000000000, 0.25, true, false, -1.5e-3] }} }}"
HAND_WRITTEN = (
    EXAMPLE
    + """
[state.glance]
service = "org.bigscreen.Glance"
path = "/org/bigscreen/Glance"
interface = "org.bigscreen.Glance"
property = "State"

[state.assist]
service = "org.bigscreen.Assist"
path = "/org/bigscreen/Assist"
interface = "org.bigscreen.Assist"
property = "State"

[buttons.info]
key = "KEY_INFO"
global = { tap = """
    + ODD
    + """ }
when = [
    { state = "glance", equals = "passive", tap = """
    + EXPAND
    + """ },
    { state = "assist", in = ["listening", "processing"], hold = [{ cec = "mute" }, """
    + ODD
    + """] },
    { state = "glance", equals = "fullscreen", tap = { keys = ["KEY_BACK"] }, repeat = true },
]

[buttons.only]
key = "KEY_F7"
when = [{ state = "glance", equals = "passive", tap = """
    + EXPAND
    + """ }]
"""
)


def rig_with(tmp_path, text=HAND_WRITTEN):
    config.parse(text)  # the daemon takes it
    return Rig(tmp_path, text)


def test_an_unrelated_change_keeps_states_when_lists_and_dbus_actions_exactly(tmp_path):
    rig = rig_with(tmp_path)
    before = tomllib.loads(HAND_WRITTEN)
    assert rig.set("lights", "global", "tap", PLAY) == ""
    after = rig.data()
    before["buttons"]["lights"]["global"]["tap"] = {"keys": ["KEY_PLAYPAUSE"]}
    assert after == before
    assert list(after["state"]) == ["glance", "assist"]
    assert list(after["buttons"]) == ["lights", "power", "info", "only"]
    text = rig.path.read_text()
    assert text.startswith(MARKER)
    saved, written = config.parse(text), config.parse(HAND_WRITTEN)
    assert saved.states == written.states
    for key in ("KEY_INFO", "KEY_F7"):
        code = config.keycodes.code(key)
        assert saved.buttons[code] == written.buttons[code]
    # Every argument keeps its type: 5000000000 stays a 64-bit whole number, 0.25 a float.
    args = after["buttons"]["info"]["global"]["tap"]["dbus"]["args"]
    assert [type(arg) for arg in args] == [str, int, int, float, bool, bool, float]


def test_a_second_save_changes_nothing_more(tmp_path):
    rig = rig_with(tmp_path)
    rig.set("lights", "global", "tap", PLAY)
    first = rig.path.read_text()
    rig.set("lights", "global", "tap", PLAY)
    assert rig.path.read_text() == first


def test_changing_the_button_that_has_when_keeps_its_when_list(tmp_path):
    rig = rig_with(tmp_path)
    when = tomllib.loads(HAND_WRITTEN)["buttons"]["info"]["when"]
    assert rig.set("info", "global", "hold", PLAY) == ""
    assert rig.data()["buttons"]["info"]["when"] == when
    assert rig.apply(op="set_mode", button="info", mode="apps") == ""
    assert rig.data()["buttons"]["info"]["when"] == when
    assert rig.apply(op="rename", button="info", name="Info") == ""
    assert rig.data()["buttons"]["Info"]["when"] == when


def test_clearing_the_last_action_of_a_button_with_when_keeps_the_button(tmp_path):
    rig = rig_with(tmp_path)
    assert rig.set("info", "global", "tap", None) == ""
    info = rig.data()["buttons"]["info"]
    assert "global" not in info
    assert info["when"] == tomllib.loads(HAND_WRITTEN)["buttons"]["info"]["when"]
    # Per app: the last app entry and "every other app" go, the button with its when list stays.
    assert rig.set("info", "app:kodi", "tap", PLAY) == ""
    assert rig.apply(op="remove_scope", button="info", scope="app:kodi") == ""
    assert set(rig.data()["buttons"]["info"]) == {"key", "when"}


def test_a_button_with_only_when_can_be_given_more_in_the_app(tmp_path):
    rig = rig_with(tmp_path)
    only = rig.button("only")
    assert (only["mode"], only["when"]) == ("apps", 1)
    assert [scope["scope"] for scope in only["scopes"]] == ["default"]
    assert rig.set("only", "default", "tap", PLAY) == ""
    assert rig.data()["buttons"]["only"]["default"] == {"tap": {"keys": ["KEY_PLAYPAUSE"]}}
    assert len(rig.data()["buttons"]["only"]["when"]) == 1


def test_the_app_is_told_how_many_when_entries_a_button_has(tmp_path):
    rig = rig_with(tmp_path)
    assert rig.button("info")["when"] == 3
    assert rig.button("lights")["when"] == 0


def test_a_dbus_action_from_a_preset_is_shown_as_that_preset(tmp_path):
    rig = rig_with(tmp_path)
    assert rig.set("star", "global", "tap", {"preset": "glance-expand"}, key="KEY_F5") == ""
    tap = rig.button("star")["scopes"][0]["tap"]
    assert (tap["preset"], tap["label"]) == ("glance-expand", "Overlay: expand to full screen")
    assert tap["label"] != "Set in the file"


def test_a_dbus_action_written_by_hand_is_labelled(tmp_path):
    rig = rig_with(tmp_path)
    tap = rig.button("info")["scopes"][0]["tap"]
    assert (tap["preset"], tap["custom"], tap["label"]) == ("", "", "D-Bus: Poke on org.bigscreen.Glance")


GLANCE_STATE = """
[state.glance]
service = "org.bigscreen.Glance"
path = "/org/bigscreen/Glance"
interface = "org.bigscreen.Glance"
property = "State"
"""


def test_a_timing_change_keeps_states_and_when_lists(tmp_path):
    rig = rig_with(tmp_path)
    assert rig.apply(op="set_timing", name="hold_ms", value=700) == ""
    expected = tomllib.loads(HAND_WRITTEN)
    expected["timing"] = {**expected.get("timing", {}), "hold_ms": 700}
    data = rig.data()
    assert data == expected
    assert list(data["state"]) == ["glance", "assist"]
    assert list(data["buttons"]) == ["lights", "power", "info", "only"]
    config.parse(rig.path.read_text())


def test_removing_a_button_takes_its_when_list_and_keeps_the_states(tmp_path):
    rig = rig_with(tmp_path)
    written = tomllib.loads(HAND_WRITTEN)
    assert rig.apply(op="remove", button="only") == ""
    data = rig.data()
    assert "only" not in data["buttons"]
    assert data["state"] == written["state"]
    assert data["buttons"]["info"]["when"] == written["buttons"]["info"]["when"]
    config.parse(rig.path.read_text())
    assert rig.apply(op="remove", button="info") == ""
    assert rig.data()["state"] == written["state"], "unused state tables stay"
    config.parse(rig.path.read_text())


def test_resetting_a_default_button_drops_its_when_list(tmp_path):
    text = (
        GLANCE_STATE
        + '\n[buttons.lights]\nkey = "KEY_COMPOSE"\nglobal = { tap = { cec = "as" } }\n'
        + 'when = [{ state = "glance", equals = "passive", tap = { cec = "mute" } }]\n'
    )
    rig = rig_with(tmp_path, text)
    assert rig.apply(op="reset", button="lights") == ""
    data = rig.data()
    assert data["buttons"]["lights"] == presets.default_buttons()["lights"]
    assert data["state"] == tomllib.loads(GLANCE_STATE)["state"]
    config.parse(rig.path.read_text())


def test_resetting_every_button_keeps_the_state_tables(tmp_path):
    rig = rig_with(tmp_path)
    assert rig.apply(op="reset_all") == ""
    data = rig.data()
    assert data["buttons"] == presets.default_buttons()
    assert data["state"] == tomllib.loads(HAND_WRITTEN)["state"]
    config.parse(rig.path.read_text())


def test_a_condition_on_a_navigation_key_survives_a_change_to_its_hold(tmp_path):
    text = (
        GLANCE_STATE
        + '\n[buttons.back]\nkey = "KEY_BACK"\n'
        + 'when = [{ state = "glance", equals = "fullscreen", tap = { keys = ["KEY_ESC"] } }]\n'
    )
    rig = rig_with(tmp_path, text)
    when = tomllib.loads(text)["buttons"]["back"]["when"]
    assert rig.set("back", "default", "hold", PLAY) == ""
    assert rig.data()["buttons"]["back"]["when"] == when
    assert rig.set("back", "default", "hold", None) == ""
    assert rig.data()["buttons"]["back"] == {"key": "KEY_BACK", "when": when}


DOUBLE_BY_HAND = (
    HAND_WRITTEN
    + """
[buttons.voice]
key = "KEY_VOICECOMMAND"
when = [{ state = "glance", equals = "idle", tap = { cec = "as" }, double = """
    + EXPAND
    + """ }]

[buttons.voice.apps."org.kde.dolphin"]
tap = { cec = "mute" }
double = [{ cec = "volup" }, """
    + ODD
    + """]
hold = { cec = "standby" }
"""
)


def test_double_taps_written_by_hand_are_kept_exactly(tmp_path):
    rig = rig_with(tmp_path, DOUBLE_BY_HAND)
    before = tomllib.loads(DOUBLE_BY_HAND)
    assert rig.set("lights", "global", "tap", PLAY) == ""
    assert rig.apply(op="set_timing", name="double_ms", value=350) == ""
    after = rig.data()
    assert after["buttons"]["voice"] == before["buttons"]["voice"]
    code = config.keycodes.code("KEY_VOICECOMMAND")
    saved = config.parse(rig.path.read_text())
    assert saved.buttons[code] == config.parse(DOUBLE_BY_HAND).buttons[code]
    assert saved.buttons[code].when[0].binding.double
    assert saved.timing.double_ms == 350
    # The app shows the per-app double tap, and changing that button's hold keeps both of them.
    (scope,) = [s for s in rig.button("voice")["scopes"] if s["scope"] == "app:org.kde.dolphin"]
    assert scope["double"]["label"]
    assert rig.set("voice", "app:org.kde.dolphin", "hold", None) == ""
    kept = rig.data()["buttons"]["voice"]
    assert kept["when"] == before["buttons"]["voice"]["when"]
    assert kept["apps"]["org.kde.dolphin"] == {
        "tap": {"cec": "mute"},
        "double": before["buttons"]["voice"]["apps"]["org.kde.dolphin"]["double"],
    }
