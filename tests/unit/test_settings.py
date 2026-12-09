import tomllib
from pathlib import Path

import pytest

import bigscreen_remote
from bigscreen_remote import config, presets
from bigscreen_remote.settings import MARKER, Settings

ROOT = Path(__file__).parents[2]
EXAMPLE = (ROOT / "config" / "config.example.toml").read_text()
PLAY = {"preset": "play-pause", "value": ""}
KODI = {"preset": "open-app", "value": "kodi"}


class Rig:
    def __init__(self, tmp_path, text=EXAMPLE, active="plasmashell"):
        self.path = tmp_path / "config.toml"
        self.lights = tmp_path / "lights.toml"
        if text is not None:
            self.path.write_text(text)
        apps = tmp_path / "share" / "applications"
        apps.mkdir(parents=True, exist_ok=True)
        (apps / "kodi.desktop").write_text("[Desktop Entry]\nType=Application\nName=Kodi\n")
        (apps / "org.you.tube.desktop").write_text("[Desktop Entry]\nType=Application\nName=YouTube\n")
        self.reloads = 0
        self.reload_error = ""
        self.settings = Settings(
            config_path=self.path,
            lights_path=self.lights,
            preset_paths=[presets.shipped_path(), tmp_path / "presets.toml"],
            app_dirs=[tmp_path / "share"],
            reload=self._reload,
            active_app=lambda: active,
        )

    def _reload(self):
        self.reloads += 1
        return self.reload_error

    def apply(self, **command):
        return self.settings.apply(command)

    def set(self, button, scope, slot, action, **extra):
        return self.apply(op="set_action", button=button, scope=scope, slot=slot, action=action, **extra)

    def data(self):
        return tomllib.loads(self.path.read_text())

    def button(self, name):
        return next(b for b in self.settings.state()["buttons"] if b["name"] == name)


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


# state


def test_state_lists_buttons_with_described_actions(rig):
    state = rig.settings.state()
    lights = rig.button("lights")
    assert (lights["key"], lights["locked"], lights["mode"]) == ("KEY_COMPOSE", "", "global")
    (scope,) = lights["scopes"]
    assert (scope["scope"], scope["title"]) == ("global", "In every app")
    assert (scope["tap"]["preset"], scope["hold"]["label"]) == ("lights-next", "Lights: off")
    assert state["comments_at_risk"] is True
    assert state["active_app"] == "plasmashell"
    assert state["error"] == ""


def test_state_ends_with_the_volume_keys_as_buttons_not_yet_saved(rig):
    volume = rig.settings.state()["buttons"][-3:]
    assert [(b["name"], b["key"], b["role"], b["saved"], b["locked"]) for b in volume] == [
        ("Volume up", "KEY_VOLUMEUP", "volume", False, ""),
        ("Volume down", "KEY_VOLUMEDOWN", "volume", False, ""),
        ("Mute", "KEY_MUTE", "volume", False, ""),
    ]
    assert volume[0]["scopes"] == [
        {
            "scope": "global",
            "title": "In every app",
            "tap": None,
            "hold": None,
            "press": None,
            "release": None,
            "double": None,
        }
    ]
    lights = rig.button("lights")
    assert (lights["role"], lights["saved"]) == ("", True)


def test_a_volume_key_can_be_given_an_action_and_is_then_listed_once(rig):
    assert rig.set("Mute", "global", "hold", PLAY, key="KEY_MUTE") == ""
    assert rig.data()["buttons"]["Mute"] == {
        "key": "KEY_MUTE",
        "global": {"hold": {"keys": ["KEY_PLAYPAUSE"]}},
    }
    buttons = rig.settings.state()["buttons"]
    assert [b["name"] for b in buttons if b["key"] == "KEY_MUTE"] == ["Mute"]
    mute = rig.button("Mute")
    assert (mute["role"], mute["saved"]) == ("volume", True)
    assert mute["scopes"][0]["tap"] is None
    assert [b["name"] for b in buttons[-2:]] == ["Volume up", "Volume down"]


def test_removing_a_volume_keys_actions_brings_back_the_plain_row(rig):
    rig.set("Mute", "global", "hold", PLAY, key="KEY_MUTE")
    assert rig.set("Mute", "global", "hold", None) == ""
    assert "Mute" not in rig.data()["buttons"]
    assert rig.settings.state()["buttons"][-1]["saved"] is False


# timing


def test_state_has_the_timing_with_defaults_filled_in(tmp_path):
    rig = Rig(tmp_path, "[timing]\nhold_ms = 900\n")
    assert rig.settings.state()["timing"] == {
        "hold_ms": 900,
        "ramp_delay_ms": 400,
        "ramp_period_ms": 300,
        "double_ms": 300,
    }
    assert Rig(tmp_path, "timing = 3\n").settings.state()["timing"]["hold_ms"] == 600


def test_set_timing_changes_one_value_and_reloads(rig):
    assert rig.apply(op="set_timing", name="ramp_period_ms", value=150) == ""
    assert rig.data()["timing"]["ramp_period_ms"] == 150
    assert config.parse(rig.path.read_text()).timing.ramp_period_ms == 150
    assert rig.reloads == 1


@pytest.mark.parametrize(
    ("name", "value", "needle"),
    [
        ("nope_ms", 100, "name"),
        (None, 100, "name"),
        ("hold_ms", 0, "greater than 0"),
        ("hold_ms", "fast", "whole number"),
        ("hold_ms", True, "whole number"),
        ("hold_ms", 1.5, "whole number"),
    ],
)
def test_set_timing_refuses_what_is_not_a_timing(rig, name, value, needle):
    before = rig.path.read_text()
    assert needle in rig.apply(op="set_timing", name=name, value=value)
    assert rig.path.read_text() == before


def test_state_uses_the_configured_volume_keys(tmp_path):
    rig = Rig(tmp_path, '[volume]\nup = "KEY_F1"\n')
    assert rig.settings.state()["buttons"][0]["key"] == "KEY_F1"


def test_state_offers_presets_apps_and_keys(rig):
    state = rig.settings.state()
    assert state["version"] == bigscreen_remote.__version__
    assert state["presets"][0] == {"id": "open-app", "name": "Open an app", "group": "Apps", "ask": "app"}
    assert state["apps"] == [{"id": "kodi", "name": "Kodi"}, {"id": "org.you.tube", "name": "YouTube"}]
    assert "KEY_ENTER" in state["keys"] and state["keys"] == sorted(state["keys"])


def test_state_per_app_button_lists_apps_then_every_other_app(tmp_path):
    rig = Rig(
        tmp_path,
        '[buttons.b]\nkey = "KEY_F1"\n[buttons.b.apps.kodi]\ntap = { cec = "mute" }\n'
        '[buttons.b.apps."not.installed"]\nhold = { cec = "as" }\n',
    )
    button = rig.button("b")
    assert button["mode"] == "apps"
    assert [(s["scope"], s["title"]) for s in button["scopes"]] == [
        ("app:kodi", "Kodi"),
        ("app:not.installed", "not.installed"),
        ("default", "In every other app"),
    ]
    assert button["scopes"][0]["tap"]["label"] == "Mute"
    assert button["scopes"][0]["hold"] is None
    assert button["scopes"][2]["tap"] is None


def test_state_with_no_file_is_empty_and_safe(tmp_path):
    state = Rig(tmp_path, None).settings.state()
    assert [b["role"] for b in state["buttons"]] == ["volume"] * 3
    assert state["comments_at_risk"] is False


def test_state_with_a_broken_file_reports_it(tmp_path):
    state = Rig(tmp_path, "not toml [").settings.state()
    assert "invalid TOML" in state["error"]
    assert len(state["buttons"]) == 3


def test_state_survives_odd_shapes_in_a_hand_written_file(tmp_path):
    rig = Rig(tmp_path, "buttons = 3\nvolume = 4\n")
    assert len(rig.settings.state()["buttons"]) == 3
    rig = Rig(
        tmp_path, "[buttons]\na = 1\n[buttons.b]\nglobal = 2\napps = 3\n[buttons.c]\nkey = 1\ndefault = 5\n"
    )
    names = [b["name"] for b in rig.settings.state()["buttons"]]
    assert names[:2] == ["b", "c"]


def test_state_marks_a_navigation_key_and_its_plain_press(tmp_path):
    text = '[buttons.ok]\nkey = "KEY_ENTER"\n[buttons.ok.global]\nhold = { cec = "as" }\n'
    rig = Rig(tmp_path, text)
    button = rig.button("ok")
    assert button["locked"] == "navigation"
    assert button["scopes"][0]["tap"]["label"] == "Works as normal"


# set_action


def test_set_action_changes_one_slot_and_reloads(rig):
    assert rig.set("lights", "global", "tap", PLAY) == ""
    table = rig.data()["buttons"]["lights"]["global"]
    assert table == {"tap": {"keys": ["KEY_PLAYPAUSE"]}, "hold": {"command": ["lights", "off"]}}
    assert rig.reloads == 1
    assert rig.path.read_text().startswith(MARKER)
    config.parse(rig.path.read_text())


def test_everything_else_in_the_file_is_kept(rig):
    rig.set("lights", "global", "tap", PLAY)
    before, after = tomllib.loads(EXAMPLE), rig.data()
    before["buttons"]["lights"]["global"]["tap"] = {"keys": ["KEY_PLAYPAUSE"]}
    assert after == before


def test_first_save_keeps_the_hand_written_file_as_a_backup_and_later_saves_do_not_touch_it(rig):
    rig.set("lights", "global", "tap", PLAY)
    backup = rig.path.with_name("config.toml.bak")
    assert backup.read_text() == EXAMPLE
    rig.set("lights", "global", "tap", KODI)
    assert backup.read_text() == EXAMPLE
    assert rig.settings.state()["comments_at_risk"] is False


def test_set_action_with_a_value_and_custom_text(rig):
    assert rig.set("lights", "global", "tap", KODI) == ""
    assert rig.set("lights", "global", "hold", {"custom": "command", "text": "kodi --x 'a b'"}) == ""
    table = rig.data()["buttons"]["lights"]["global"]
    assert table["tap"] == {"command": ["gtk-launch", "kodi"]}
    assert table["hold"] == {"command": ["kodi", "--x", "a b"]}
    assert rig.button("lights")["scopes"][0]["tap"]["label"] == "Open Kodi"


def test_set_action_creates_a_button(rig):
    assert rig.set("star", "global", "tap", PLAY, key="KEY_F5") == ""
    assert rig.data()["buttons"]["star"] == {"key": "KEY_F5", "global": {"tap": {"keys": ["KEY_PLAYPAUSE"]}}}


def test_set_action_creates_a_per_app_button(rig):
    assert rig.set("star", "app:kodi", "hold", PLAY, key="KEY_F5") == ""
    assert rig.data()["buttons"]["star"] == {
        "key": "KEY_F5",
        "apps": {"kodi": {"hold": {"keys": ["KEY_PLAYPAUSE"]}}},
    }
    assert rig.set("star", "default", "tap", KODI) == ""
    assert rig.data()["buttons"]["star"]["default"] == {"tap": {"command": ["gtk-launch", "kodi"]}}


def test_clearing_a_slot_and_then_the_last_one_removes_the_button(rig):
    assert rig.set("lights", "global", "hold", None) == ""
    assert rig.data()["buttons"]["lights"]["global"] == {"tap": {"command": ["lights", "cycle"]}}
    assert rig.set("lights", "global", "tap", None) == ""
    assert "lights" not in rig.data()["buttons"]


def test_clearing_the_last_button_leaves_a_valid_file(tmp_path):
    rig = Rig(tmp_path, '[buttons.a]\nkey = "KEY_F1"\nglobal = { tap = { cec = "as" } }\n')
    assert rig.set("a", "global", "tap", None) == ""
    assert rig.data().get("buttons", {}) == {}


def test_setting_hold_drops_repeat(tmp_path):
    rig = Rig(tmp_path, '[buttons.a]\nkey = "KEY_F1"\nglobal = { tap = { cec = "as" }, repeat = true }\n')
    assert rig.set("a", "global", "hold", PLAY) == ""
    assert "repeat" not in rig.data()["buttons"]["a"]["global"]
    assert rig.set("a", "global", "tap", PLAY) == ""


def test_an_action_list_written_by_hand_survives_an_unrelated_edit(tmp_path):
    text = '[buttons.a]\nkey = "KEY_F1"\nglobal = { tap = [{ cec = "as" }, { cec = "mute" }] }\n' + (
        '[buttons.b]\nkey = "KEY_F2"\nglobal = { tap = { cec = "as" } }\n'
    )
    rig = Rig(tmp_path, text)
    assert rig.set("b", "global", "tap", PLAY) == ""
    assert rig.data()["buttons"]["a"]["global"]["tap"] == [{"cec": "as"}, {"cec": "mute"}]
    assert rig.button("a")["scopes"][0]["tap"]["label"] == "2 actions (set in the file)"


def test_an_app_id_with_dots_and_spaces_round_trips(rig):
    assert rig.set("star", "app:org.you tube", "tap", PLAY, key="KEY_F5") == ""
    assert list(rig.data()["buttons"]["star"]["apps"]) == ["org.you tube"]


@pytest.mark.parametrize(
    ("command", "needle"),
    [
        ({"button": "", "scope": "global", "slot": "tap", "action": PLAY}, "name"),
        ({"button": "new", "scope": "global", "slot": "tap", "action": PLAY}, "press the button"),
        (
            {"button": "new", "key": "KEY_NOPE", "scope": "global", "slot": "tap", "action": PLAY},
            "unknown key",
        ),
        (
            {"button": "new", "key": "KEY_COMPOSE", "scope": "global", "slot": "tap", "action": PLAY},
            '"lights"',
        ),
        ({"button": "lights", "scope": "global", "slot": "bogus", "action": PLAY}, "slot"),
        (
            {"button": "star", "key": "KEY_F5", "scope": "global", "slot": "release", "action": PLAY},
            "with a hold",
        ),
        ({"button": "lights", "scope": "bogus", "slot": "tap", "action": PLAY}, "scope"),
        ({"button": "lights", "scope": "app:", "slot": "tap", "action": PLAY}, "scope"),
        ({"button": "lights", "scope": "default", "slot": "tap", "action": PLAY}, "same in every app"),
        (
            {"button": "lights", "scope": "global", "slot": "tap", "action": {"preset": "nope"}},
            "unknown ready-made",
        ),
        (
            {"button": "lights", "scope": "global", "slot": "tap", "action": {"preset": "open-app"}},
            "choose one",
        ),
        (
            {
                "button": "lights",
                "scope": "global",
                "slot": "tap",
                "action": {"custom": "cec", "text": "bad"},
            },
            "CEC",
        ),
        (
            {
                "button": "lights",
                "scope": "global",
                "slot": "tap",
                "action": {"custom": "keys", "text": "nope1 x"},
            },
            "unknown key",
        ),
        ({"button": "lights", "scope": "global", "slot": "tap", "action": 5}, "action"),
        ({"button": "lights", "scope": "global", "slot": "tap", "action": {}}, "action"),
        ({"button": "lights", "scope": "global", "slot": "tap"}, "action"),
    ],
)
def test_set_action_problems_change_nothing(rig, command, needle):
    result = rig.apply(op="set_action", **command)
    assert needle in result, result
    assert rig.path.read_text() == EXAMPLE
    assert rig.reloads == 0


def test_per_app_scope_on_a_new_button_then_global_is_refused(rig):
    rig.set("star", "app:kodi", "tap", PLAY, key="KEY_F5")
    assert "different per app" in rig.set("star", "global", "tap", PLAY)


# navigation keys


def test_a_navigation_keys_plain_press_cannot_be_changed(rig):
    result = rig.set("ok", "global", "tap", PLAY, key="KEY_ENTER")
    assert "plain press" in result
    assert rig.path.read_text() == EXAMPLE


def test_hold_on_a_navigation_key_keeps_its_plain_press(rig):
    assert rig.set("ok", "global", "hold", PLAY, key="KEY_ENTER") == ""
    assert rig.data()["buttons"]["ok"]["global"] == {
        "hold": {"keys": ["KEY_PLAYPAUSE"]},
        "tap": {"keys": ["KEY_ENTER"]},
    }


def test_hold_on_a_navigation_key_in_one_app_passes_it_through_everywhere_else(rig):
    assert rig.set("ok", "app:org.you.tube", "hold", PLAY, key="KEY_ENTER") == ""
    button = rig.data()["buttons"]["ok"]
    assert button["apps"]["org.you.tube"] == {
        "hold": {"keys": ["KEY_PLAYPAUSE"]},
        "tap": {"keys": ["KEY_ENTER"]},
    }
    assert button["default"] == {"tap": {"keys": ["KEY_ENTER"]}, "repeat": True}
    assert rig.set("ok", "default", "hold", KODI) == ""
    assert rig.data()["buttons"]["ok"]["default"] == {
        "tap": {"keys": ["KEY_ENTER"]},
        "hold": {"command": ["gtk-launch", "kodi"]},
    }


def test_clearing_the_only_hold_of_a_navigation_key_removes_the_button(rig):
    rig.set("ok", "app:kodi", "hold", PLAY, key="KEY_ENTER")
    assert rig.set("ok", "app:kodi", "hold", None) == ""
    assert "ok" not in rig.data()["buttons"]


# the other commands


def test_set_mode_to_apps_and_back(rig):
    assert rig.apply(op="set_mode", button="lights", mode="apps") == ""
    button = rig.data()["buttons"]["lights"]
    assert "global" not in button and button["default"]["tap"] == {"command": ["lights", "cycle"]}
    assert rig.apply(op="set_mode", button="lights", mode="apps") == ""
    rig.set("lights", "app:kodi", "tap", PLAY)
    assert rig.apply(op="set_mode", button="lights", mode="global") == ""
    button = rig.data()["buttons"]["lights"]
    assert "apps" not in button and "default" not in button
    assert button["global"]["tap"] == {"command": ["lights", "cycle"]}
    assert rig.apply(op="set_mode", button="lights", mode="global") == ""


def test_set_mode_to_global_needs_an_every_other_app_action(rig):
    rig.set("star", "app:kodi", "tap", PLAY, key="KEY_F5")
    assert "every other app" in rig.apply(op="set_mode", button="star", mode="global")
    assert "mode" in rig.apply(op="set_mode", button="star", mode="bogus")
    assert "no button" in rig.apply(op="set_mode", button="nope", mode="apps")


def test_rename_keeps_the_order(rig):
    assert rig.apply(op="rename", button="lights", name="glow") == ""
    assert list(rig.data()["buttons"]) == ["glow", "power"]
    assert "already" in rig.apply(op="rename", button="glow", name="power")
    assert "name" in rig.apply(op="rename", button="glow", name=" ")
    assert rig.apply(op="rename", button="glow", name="glow") == ""
    assert "no button" in rig.apply(op="rename", button="nope", name="x")


def test_remove(rig):
    assert rig.apply(op="remove", button="lights") == ""
    assert list(rig.data()["buttons"]) == ["power"]
    assert "no button" in rig.apply(op="remove", button="lights")


def test_remove_scope(rig):
    rig.set("star", "app:kodi", "tap", PLAY, key="KEY_F5")
    rig.set("star", "default", "tap", KODI)
    assert rig.apply(op="remove_scope", button="star", scope="app:kodi") == ""
    assert "apps" not in rig.data()["buttons"]["star"]
    assert rig.apply(op="remove_scope", button="star", scope="app:kodi") == ""
    assert rig.apply(op="remove_scope", button="star", scope="default") == ""
    assert "star" not in rig.data()["buttons"]
    assert "scope" in rig.apply(op="remove_scope", button="lights", scope="global")


def test_reset_one_and_all(rig):
    rig.set("lights", "global", "tap", PLAY)
    rig.set("star", "global", "tap", PLAY, key="KEY_F5")
    assert rig.apply(op="reset", button="lights") == ""
    assert rig.data()["buttons"]["lights"] == presets.default_buttons()["lights"]
    assert "no default" in rig.apply(op="reset", button="star")
    assert rig.apply(op="reset_all") == ""
    assert rig.data()["buttons"] == presets.default_buttons()


@pytest.mark.parametrize(
    "command", [None, 3, "x", [], {}, {"op": "bogus"}, {"op": "set_action"}, {"op": "rename"}]
)
def test_malformed_commands_return_a_message(rig, command):
    assert rig.settings.apply(command) != ""
    assert rig.path.read_text() == EXAMPLE


def test_a_broken_config_file_is_not_overwritten(tmp_path):
    rig = Rig(tmp_path, "not toml [")
    assert "invalid TOML" in rig.set("a", "global", "tap", PLAY, key="KEY_F1")
    assert rig.path.read_text() == "not toml ["


def test_a_missing_config_file_is_created(tmp_path):
    rig = Rig(tmp_path, None)
    assert rig.set("a", "global", "tap", PLAY, key="KEY_F1") == ""
    assert rig.data() == {"buttons": {"a": {"key": "KEY_F1", "global": {"tap": {"keys": ["KEY_PLAYPAUSE"]}}}}}
    assert not rig.path.with_name("config.toml.bak").exists()


def test_a_result_the_daemon_would_refuse_is_not_written(tmp_path):
    rig = Rig(tmp_path, "[timing]\nhold_ms = -1\n")
    result = rig.set("a", "global", "tap", PLAY, key="KEY_F1")
    assert "timing.hold_ms" in result
    assert rig.path.read_text() == "[timing]\nhold_ms = -1\n"


def test_a_failed_write_leaves_the_file_and_says_so(rig, monkeypatch):
    def refuse(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("bigscreen_remote.settings.os.replace", refuse)
    assert "Permission denied" in rig.set("lights", "global", "tap", PLAY)
    assert rig.path.read_text() == EXAMPLE
    assert list(rig.path.parent.glob("*.tmp")) == []


def test_a_reload_problem_is_returned(rig):
    rig.reload_error = "cec: went wrong"
    assert rig.set("lights", "global", "tap", PLAY) == "cec: went wrong"


# lights


def test_lights_default_when_there_is_no_file(rig):
    assert rig.settings.state()["lights"] == {"hyperhdr": "", "ledfx": "", "wled": [], "switch_gap_s": 0.15}


def test_set_lights_writes_the_file_and_keeps_other_settings(rig):
    rig.lights.write_text('hyperhdr = "http://old"\nextra = 1\n')
    new = {"hyperhdr": " http://h ", "ledfx": "http://l", "wled": ["1.2.3.4", " "], "switch_gap_s": 0.5}
    assert rig.apply(op="set_lights", lights=new) == ""
    assert tomllib.loads(rig.lights.read_text()) == {
        "hyperhdr": "http://h",
        "ledfx": "http://l",
        "wled": ["1.2.3.4"],
        "switch_gap_s": 0.5,
        "extra": 1,
    }
    assert rig.settings.state()["lights"]["wled"] == ["1.2.3.4"]
    assert rig.reloads == 0


@pytest.mark.parametrize(
    ("lights", "needle"),
    [
        (None, "lights"),
        ({"hyperhdr": 3}, "hyperhdr"),
        ({"hyperhdr": "", "ledfx": "", "wled": "x", "switch_gap_s": 1}, "wled"),
        ({"hyperhdr": "", "ledfx": "", "wled": [3], "switch_gap_s": 1}, "wled"),
        ({"hyperhdr": "", "ledfx": "", "wled": [], "switch_gap_s": "x"}, "switch_gap_s"),
        ({"hyperhdr": "", "ledfx": "", "wled": [], "switch_gap_s": -1}, "switch_gap_s"),
        ({"hyperhdr": "", "ledfx": "", "wled": [], "switch_gap_s": True}, "switch_gap_s"),
    ],
)
def test_set_lights_problems(rig, lights, needle):
    assert needle in rig.apply(op="set_lights", lights=lights)
    assert not rig.lights.exists()


def test_a_broken_lights_file_reads_as_defaults_and_is_replaced(rig):
    rig.lights.write_text("not toml [")
    assert rig.settings.state()["lights"]["hyperhdr"] == ""
    good = {"hyperhdr": "h", "ledfx": "l", "wled": [], "switch_gap_s": 1}
    assert rig.apply(op="set_lights", lights=good) == ""
    assert tomllib.loads(rig.lights.read_text())["hyperhdr"] == "h"


def test_a_failed_lights_write_says_so(rig, monkeypatch):
    def refuse(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("bigscreen_remote.settings.os.replace", refuse)
    good = {"hyperhdr": "h", "ledfx": "l", "wled": [], "switch_gap_s": 1}
    assert "Permission denied" in rig.apply(op="set_lights", lights=good)


def test_a_config_that_is_not_text_is_reported_and_left_alone(rig):
    rig.path.write_bytes(b"\xff\xfe")
    assert "cannot read" in rig.settings.state()["error"]
    assert "cannot read" in rig.set("lights", "global", "tap", PLAY)
    assert rig.path.read_bytes() == b"\xff\xfe"


TOGGLE, PREPARE = {"preset": "assist-toggle", "value": ""}, {"preset": "assist-prepare", "value": ""}
HOLD, FINISH = {"preset": "assist-hold", "value": ""}, {"preset": "assist-finish", "value": ""}


def test_the_assistant_button_is_set_up_slot_by_slot(rig):
    assert rig.set("voice", "global", "tap", TOGGLE, key="KEY_VOICECOMMAND") == ""
    assert (
        rig.set("voice", "global", "press", PREPARE)
        == "this runs only with a hold: set what holding it does first"
    )
    assert rig.set("voice", "global", "hold", HOLD) == ""
    assert rig.set("voice", "global", "press", PREPARE) == ""
    assert rig.set("voice", "global", "release", FINISH) == ""
    table = rig.data()["buttons"]["voice"]["global"]
    assert list(table) == ["tap", "hold", "press", "release"]
    assert "finish" in table["release"]["dbus"]["args"][0]
    shown = rig.button("voice")["scopes"][0]
    assert shown["press"]["label"] == "Assistant: get ready to listen"
    assert shown["release"]["label"] == "Assistant: answer what was heard"
    (button,) = [b for b in config.parse(rig.path.read_text()).buttons.values() if b.name == "voice"]
    binding = button.global_
    assert binding.press and binding.release
    # Taking the hold away takes what goes with it.
    assert rig.set("voice", "global", "hold", None) == ""
    assert list(rig.data()["buttons"]["voice"]["global"]) == ["tap"]
    assert rig.button("voice")["scopes"][0]["release"] is None


QUICK_MENU = {"preset": "glance-tv-controls", "value": ""}


def test_the_glance_quick_menu_goes_on_a_double_tap_of_the_assistant_button(rig):
    assert rig.set("voice", "global", "tap", TOGGLE, key="KEY_VOICECOMMAND") == ""
    assert rig.set("voice", "global", "double", QUICK_MENU) == ""
    table = rig.data()["buttons"]["voice"]["global"]
    assert list(table) == ["tap", "double"]
    request = table["double"]["dbus"]
    assert (request["service"], request["method"]) == ("org.bigscreen.Glance", "Execute")
    assert '"command": "open", "experience": "tv-controls"' in request["args"][0]
    shown = rig.button("voice")["scopes"][0]
    assert shown["double"]["label"] == "Open Glance quick menu"
    assert shown["tap"]["label"] == "Assistant: listen, or stop"
    (button,) = [b for b in config.parse(rig.path.read_text()).buttons.values() if b.name == "voice"]
    assert button.global_.tap and button.global_.double


def test_a_double_tap_alone_keeps_the_button_and_drops_repeat(rig):
    assert rig.set("menu", "global", "double", QUICK_MENU, key="KEY_F6") == ""
    assert list(rig.data()["buttons"]["menu"]["global"]) == ["double"]
    assert rig.button("menu")["scopes"][0]["tap"] is None
    # Taking it away again removes the button: it does nothing of its own any more.
    assert rig.set("menu", "global", "double", None) == ""
    assert "menu" not in rig.data().get("buttons", {})


def test_a_button_that_repeats_stops_repeating_when_it_gets_a_double_tap(rig):
    rig.path.write_text(
        "[buttons.skip]\nkey = 'KEY_F7'\nglobal = { tap = { keys = ['KEY_RIGHT'] }, repeat = true }\n"
    )
    assert rig.set("skip", "global", "double", QUICK_MENU) == ""
    assert list(rig.data()["buttons"]["skip"]["global"]) == ["tap", "double"]
    config.parse(rig.path.read_text())


def test_a_navigation_button_cannot_wait_for_a_second_press(rig):
    refusal = rig.set("ok", "global", "double", QUICK_MENU, key="KEY_ENTER")
    assert refusal == "this button moves around the screen and cannot wait for a second press"


def test_the_double_tap_time_is_a_timing(rig):
    assert rig.settings.state()["timing"]["double_ms"] == 300
    assert rig.apply(op="set_timing", name="double_ms", value=400) == ""
    assert rig.settings.state()["timing"]["double_ms"] == 400
    assert config.parse(rig.path.read_text()).timing.double_ms == 400


def test_a_new_button_given_only_the_quick_menu_as_its_double_tap_from_the_app(rig):
    """The flow in the app: Buttons, the button, Press twice, Overlays, Open Glance quick menu."""
    state = rig.settings.state()
    (preset,) = [p for p in state["presets"] if p["id"] == QUICK_MENU["preset"]]
    assert (preset["name"], preset["group"], preset["ask"]) == ("Open Glance quick menu", "Overlays", "")
    assert rig.set("Quick menu", "global", "double", QUICK_MENU, key="KEY_F8") == ""
    shown = rig.button("Quick menu")
    assert shown["scopes"][0]["double"]["preset"] == "glance-tv-controls"
    assert shown["scopes"][0]["tap"] is None  # a single press stays the key as normal
    (button,) = [b for b in config.parse(rig.path.read_text()).buttons.values() if b.name == "Quick menu"]
    (spec,) = button.global_.double
    assert '"experience": "tv-controls"' in spec.args[0]
