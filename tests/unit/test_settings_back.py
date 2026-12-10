"""The settings app's one switch for Back's routing: it writes and removes exactly its own
`[state.NAME]` tables and `when` entries, keeps everything else, and refuses rather than guess."""

import copy
import tomllib

import pytest

from bigscreen_remote import back, config
from tests.unit.test_settings import EXAMPLE, Rig

ON = {"enabled": True, "problem": ""}
OFF = {"enabled": False, "problem": ""}
FOREIGN = {"state": "kodi", "equals": "playing", "tap": {"cec": "as"}}
KODI = (
    "[state.kodi]\nservice = 'org.example.Kodi'\npath = '/kodi'\ninterface = 'org.example.Kodi'\n"
    "property = 'State'\n"
)


def switch(rig, enabled):
    return rig.apply(op="set_back_routing", enabled=enabled)


def routing(rig):
    return rig.settings.state()["back_routing"]


def test_off_in_a_new_install_and_on_in_one_step(tmp_path):
    rig = Rig(tmp_path)
    before = tomllib.loads(EXAMPLE)
    assert routing(rig) == OFF
    assert switch(rig, True) == ""
    assert rig.reloads == 1
    data = rig.data()
    assert data["state"] == back.STATES
    assert data["buttons"]["back"] == {"key": "KEY_BACK", "when": back.ENTRIES}
    assert routing(rig) == ON
    # Everything else is as it was.
    for name, table in before["buttons"].items():
        assert data["buttons"][name] == table
    parsed = config.parse(rig.path.read_text())
    (button,) = [b for b in parsed.buttons.values() if b.name == "back"]
    assert [c.state for c in button.when] == ["glance", "assist_presented", "previous_app"]


def test_switching_on_twice_changes_nothing_more(tmp_path):
    rig = Rig(tmp_path)
    switch(rig, True)
    first = rig.path.read_text()
    assert switch(rig, True) == ""
    assert rig.path.read_text() == first


def test_off_again_leaves_the_file_as_the_app_would_write_it_without(tmp_path):
    rig = Rig(tmp_path)
    rig.set("lights", "global", "tap", {"preset": "play-pause", "value": ""})
    without = rig.path.read_text()
    switch(rig, True)
    assert switch(rig, False) == ""
    assert rig.path.read_text() == without
    assert routing(rig) == OFF


def test_a_back_button_of_its_own_keeps_its_name_hold_and_other_when_entries_in_order(tmp_path):
    text = (
        EXAMPLE
        + KODI
        + "[buttons.\"Zurück\"]\nkey = 'KEY_BACK'\n"
        + "global = { tap = { keys = ['KEY_BACK'] }, hold = { cec = 'standby' } }\n"
        + "when = [{ state = 'kodi', equals = 'playing', tap = { cec = 'as' } },"
        + " { state = 'kodi', equals = 'paused', tap = { cec = 'mute' } }]\n"
    )
    rig = Rig(tmp_path, text)
    original = tomllib.loads(text)["buttons"]["Zurück"]
    assert switch(rig, True) == ""
    table = rig.data()["buttons"]["Zurück"]
    assert table["when"] == back.ENTRIES + original["when"]
    assert table["global"] == original["global"]
    assert "back" not in rig.data()["buttons"]
    assert switch(rig, False) == ""
    assert rig.data()["buttons"]["Zurück"] == original
    assert rig.data()["state"] == {"kodi": tomllib.loads(KODI)["state"]["kodi"]}


def test_identical_state_tables_written_by_hand_are_shared_and_kept_while_used(tmp_path):
    glance = "[state.glance]\n" + "".join(f"{k} = '{v}'\n" for k, v in back.STATES["glance"].items())
    text = (
        EXAMPLE
        + glance
        + "[buttons.info]\nkey = 'KEY_INFO'\n"
        + "when = [{ state = 'glance', equals = 'passive', tap = { cec = 'as' } }]\n"
    )
    rig = Rig(tmp_path, text)
    assert switch(rig, True) == ""
    assert switch(rig, False) == ""
    data = rig.data()
    assert data["state"] == {"glance": back.STATES["glance"]}  # info still uses it
    assert "back" not in data["buttons"]


@pytest.mark.parametrize(
    ("extra", "problem"),
    [
        (
            "[state.glance]\nservice = 'org.example.Other'\npath = '/o'\ninterface = 'org.example.Other'\n"
            "property = 'State'\n",
            "[state.glance] in config.toml is not Glance's State; rename it there first",
        ),
        (
            KODI
            + "[buttons.b]\nkey = 'KEY_BACK'\n"
            + "when = [{ state = 'previous_app', equals = 'true', tap = { cec = 'as' } }]\n",
            "Back already has its own entry for previous_app in config.toml; change it there",
        ),
        (
            "[buttons.b]\nkey = 'KEY_BACK'\nwhen = 'nonsense'\n",
            "Back's when list in config.toml is not a list; fix it there first",
        ),
    ],
)
def test_a_conflicting_file_is_refused_and_left_alone(tmp_path, extra, problem):
    rig = Rig(tmp_path, EXAMPLE + extra)
    before = rig.path.read_text()
    assert routing(rig) == {"enabled": False, "problem": problem}
    assert switch(rig, True) == problem
    assert switch(rig, False) == problem
    assert rig.path.read_text() == before


def test_entries_moved_away_from_the_front_are_a_conflict(tmp_path):
    rig = Rig(tmp_path, EXAMPLE + KODI)
    switch(rig, True)
    data = rig.data()
    data["buttons"]["back"]["when"] = [FOREIGN, *back.ENTRIES]
    from bigscreen_remote.tomlwriter import dumps

    rig.path.write_text(dumps(data, inline_depth=4))
    problem = "Back's entries in config.toml were changed by hand; change them there"
    assert routing(rig) == {"enabled": False, "problem": problem}
    assert switch(rig, False) == problem


def test_a_changed_entry_of_its_own_is_a_conflict(tmp_path):
    rig = Rig(tmp_path)
    switch(rig, True)
    data = rig.data()
    changed = copy.deepcopy(back.ENTRIES)
    changed[0]["in"] = ["fullscreen"]
    data["buttons"]["back"]["when"] = changed
    from bigscreen_remote.tomlwriter import dumps

    rig.path.write_text(dumps(data, inline_depth=4))
    assert (
        routing(rig)["problem"] == "Back already has its own entry for glance in config.toml; change it there"
    )


def test_the_switch_needs_true_or_false(tmp_path):
    rig = Rig(tmp_path)
    assert switch(rig, "yes") == "enabled: must be true or false"


def test_the_name_back_taken_by_another_key(tmp_path):
    rig = Rig(tmp_path, EXAMPLE + "[buttons.back]\nkey = 'KEY_F9'\nglobal = { tap = { cec = 'as' } }\n")
    assert switch(rig, True) == ""
    data = rig.data()["buttons"]
    assert data["back"]["key"] == "KEY_F9"
    assert data["Back button"] == {"key": "KEY_BACK", "when": back.ENTRIES}


def test_other_changes_in_the_app_keep_the_routing(tmp_path):
    rig = Rig(tmp_path)
    switch(rig, True)
    # A button with only a `when` list is "different per app" in the app: its hold is set there.
    assert rig.set("back", "default", "hold", {"preset": "play-pause", "value": ""}) == ""
    assert routing(rig) == ON
    table = rig.data()["buttons"]["back"]
    assert table["when"] == back.ENTRIES
    assert table["default"]["tap"] == {"keys": ["KEY_BACK"]}  # its plain press stays the key
    assert rig.apply(op="set_timing", name="hold_ms", value=700) == ""
    assert routing(rig) == ON
    # The hold stays when the routing goes.
    assert switch(rig, False) == ""
    assert "when" not in rig.data()["buttons"]["back"]
    assert rig.data()["buttons"]["back"]["default"]["hold"] == {"keys": ["KEY_PLAYPAUSE"]}
