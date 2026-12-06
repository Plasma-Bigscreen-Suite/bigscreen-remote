import json
import logging
import tomllib
from pathlib import Path

import pytest

from bigscreen_remote import presets
from bigscreen_remote.actions import parse_action
from bigscreen_remote.presets import Preset, build, custom, describe, load

ROOT = Path(__file__).parents[2]
OPEN = Preset("open-app", "Open an app", "Apps", "app", {"command": ["gtk-launch", "{app}"]}, "Open {value}")
PLAY = Preset("play", "Play/pause", "Media", "", {"keys": ["KEY_PLAYPAUSE"]})
KEY = Preset("send-key", "Send a key", "Navigation", "key", {"keys": ["{key}"]}, "Key {value}")
ALL = [OPEN, PLAY, KEY]


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text)
    return path


def test_shipped_presets_load_and_every_one_builds_a_valid_action():
    shipped = load([presets.shipped_path()])
    assert [p.id for p in shipped][:2] == ["open-app", "play-pause"]
    assert {p.group for p in shipped} == {
        "Apps",
        "Media",
        "Navigation",
        "Lights",
        "TV",
        "PC",
        "Assistant",
        "Overlays",
        "Screensaver",
        "Other",
    }
    for preset in shipped:
        parse_action(build(preset, presets.SAMPLES[preset.ask]), preset.id)


def test_shipped_defaults_match_the_example_config():
    example = tomllib.loads((ROOT / "config" / "config.example.toml").read_text())
    assert presets.default_buttons() == example["buttons"]


def test_a_later_file_adds_and_replaces_by_id(tmp_path):
    first = write(tmp_path, "a.toml", '[[preset]]\nid="x"\nname="X"\ngroup="G"\naction={nothing=true}\n')
    second = write(
        tmp_path,
        "b.toml",
        '[[preset]]\nid="x"\nname="X2"\ngroup="G"\naction={cec="mute"}\n'
        '[[preset]]\nid="y"\nname="Y"\ngroup="G"\nask="text"\naction={command=["say","{text}"]}\n',
    )
    loaded = load([first, second, tmp_path / "missing.toml"])
    assert [(p.id, p.name) for p in loaded] == [("x", "X2"), ("y", "Y")]


@pytest.mark.parametrize(
    ("text", "needle"),
    [
        ("not toml [", "invalid TOML"),
        ('[[preset]]\nname="n"\ngroup="g"\naction={nothing=true}', "preset[0].id: must be text"),
        ('[[preset]]\nid="i"\nname=""\ngroup="g"\naction={nothing=true}', "preset[0].name: must be text"),
        ('[[preset]]\nid="i"\nname="n"\naction={nothing=true}', "preset[0].group: must be text"),
        ('[[preset]]\nid="i"\nname="n"\ngroup="g"\nask="x"\naction={nothing=true}', "preset[0].ask: must be"),
        ('[[preset]]\nid="i"\nname="n"\ngroup="g"\nlabel=3\naction={nothing=true}', "preset[0].label: must"),
        ('[[preset]]\nid="i"\nname="n"\ngroup="g"\naction={bogus=1}', "preset[0].action: unknown action"),
        ('[[preset]]\nid="i"\nname="n"\ngroup="g"', "preset[0].action: must be a table"),
        ('[[preset]]\nid="i"\nname="n"\ngroup="g"\nask="key"\naction={nothing=true}', "has no {key}"),
        (
            '[[preset]]\nid="i"\nname="n"\ngroup="g"\nextra=1\naction={nothing=true}',
            "preset[0].extra: unknown",
        ),
    ],
)
def test_bad_presets_are_skipped_and_logged(tmp_path, caplog, text, needle):
    good = '\n[[preset]]\nid="ok"\nname="OK"\ngroup="G"\naction={nothing=true}\n'
    path = write(tmp_path, "p.toml", text + good)
    with caplog.at_level(logging.WARNING):
        loaded = load([path])
    assert needle in caplog.text
    assert [p.id for p in loaded] in ([], ["ok"])


def test_preset_must_be_a_list_of_tables(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        assert load([write(tmp_path, "p.toml", "preset = 3")]) == []
    assert "preset: must be a list of tables" in caplog.text


def test_an_unreadable_file_is_skipped(tmp_path, caplog):
    path = write(tmp_path, "p.toml", "")
    path.write_bytes(b"\xff\xfe")
    with caplog.at_level(logging.WARNING):
        assert load([path]) == []
    assert "p.toml" in caplog.text


def test_build_fills_the_placeholder():
    assert build(OPEN, "org.kde.dolphin") == {"command": ["gtk-launch", "org.kde.dolphin"]}
    assert build(PLAY, "") == {"keys": ["KEY_PLAYPAUSE"]}


def test_build_fills_nested_values():
    preset = Preset("p", "P", "G", "text", {"command": ["sh", "-c", "echo {text}"], "timeout_s": 2})
    assert build(preset, "hi") == {"command": ["sh", "-c", "echo hi"], "timeout_s": 2}


def test_build_needs_a_value_when_the_preset_asks():
    with pytest.raises(ValueError, match="Open an app: choose one first"):
        build(OPEN, " ")


def test_describe_a_plain_preset():
    assert describe({"keys": ["KEY_PLAYPAUSE"]}, ALL, {}) == {
        "label": "Play/pause",
        "preset": "play",
        "value": "",
        "custom": "",
        "text": "KEY_PLAYPAUSE",
    }


def test_describe_a_preset_with_a_value_uses_the_app_name():
    described = describe({"command": ["gtk-launch", "org.kde.dolphin"]}, ALL, {"org.kde.dolphin": "Dolphin"})
    assert (described["label"], described["preset"], described["value"]) == (
        "Open Dolphin",
        "open-app",
        "org.kde.dolphin",
    )
    assert describe({"command": ["gtk-launch", "x"]}, ALL, {})["label"] == "Open x"
    assert describe({"keys": ["KEY_F5"]}, ALL, {})["label"] == "Key KEY_F5"


def test_describe_without_a_label_template_uses_the_name_and_value():
    preset = Preset("p", "Say", "G", "text", {"command": ["say", "{text}"]})
    assert describe({"command": ["say", "hi"]}, [preset], {})["label"] == "Say: hi"


@pytest.mark.parametrize(
    ("action", "custom_kind", "text", "label"),
    [
        ({"keys": ["KEY_LEFTCTRL", "KEY_F"]}, "keys", "KEY_LEFTCTRL KEY_F", "Keys: KEY_LEFTCTRL KEY_F"),
        ({"command": ["a b", "c"], "timeout_s": 3}, "command", "'a b' c", "Run: 'a b' c"),
        ({"cec": "tx 10:36"}, "cec", "tx 10:36", "CEC: tx 10:36"),
        ({"nothing": True}, "", "", "Nothing"),
        ([{"cec": "as"}, {"cec": "mute"}], "", "", "2 actions (set in the file)"),
        ({"weird": 1}, "", "", "Set in the file"),
        ("junk", "", "", "Set in the file"),
    ],
)
def test_describe_custom_actions(action, custom_kind, text, label):
    described = describe(action, [], {})
    assert (described["custom"], described["text"], described["label"], described["preset"]) == (
        custom_kind,
        text,
        label,
        "",
    )


def test_describe_does_not_match_a_different_shape():
    assert describe({"command": ["gtk-launch", "a", "b"]}, ALL, {})["preset"] == ""
    assert describe({"command": ["gtk-launch"]}, ALL, {})["preset"] == ""
    assert describe({"command": ["other", "a"]}, ALL, {})["preset"] == ""
    assert describe({"keys": ["KEY_PLAYPAUSE"], "x": 1}, ALL, {})["preset"] == ""
    assert describe({"keys": [3]}, ALL, {})["preset"] == ""


def test_describe_matches_a_placeholder_inside_text():
    preset = Preset("p", "Echo", "G", "text", {"command": ["sh", "-c", "echo {text}!"]})
    assert describe({"command": ["sh", "-c", "echo hi there!"]}, [preset], {})["value"] == "hi there"
    assert describe({"command": ["sh", "-c", "print hi"]}, [preset], {})["preset"] == ""


def test_custom_keys():
    assert custom("keys", "leftctrl KEY_F btn_left") == {"keys": ["KEY_LEFTCTRL", "KEY_F", "BTN_LEFT"]}


def test_custom_command_and_cec():
    assert custom("command", "kodi --fullscreen 'a b'") == {"command": ["kodi", "--fullscreen", "a b"]}
    assert custom("cec", "  mute ") == {"cec": "mute"}


@pytest.mark.parametrize(
    ("kind", "text", "needle"),
    [
        ("keys", "  ", "type at least one key"),
        ("command", "", "type a command"),
        ("command", "unclosed 'quote", "quotation"),
        ("cec", "", "type a CEC command"),
        ("bogus", "x", "unknown kind of action"),
    ],
)
def test_custom_errors(kind, text, needle):
    with pytest.raises(ValueError, match=needle):
        custom(kind, text)


def test_build_accepts_a_key_typed_the_short_way():
    assert build(KEY, " f5 ") == {"keys": ["KEY_F5"]}
    assert build(KEY, "btn_left") == {"keys": ["BTN_LEFT"]}
    assert build(KEY, "KEY_SPACE") == {"keys": ["KEY_SPACE"]}


def test_the_power_menu_is_a_shipped_preset_and_the_default_hold_of_power():
    menu = next(p for p in load([presets.shipped_path()]) if p.id == "power-menu")
    assert menu.action == {"command": ["qdbus6", "org.kde.LogoutPrompt", "/LogoutPrompt", "promptAll"]}
    assert presets.default_buttons()["power"]["global"]["hold"] == menu.action


# The components of the Plasma Bigscreen Suite: Execute(s) on bus name = interface, with a
# fixed JSON request (contracts.md, sections 1 to 4 and 8).
COMPONENT_PRESETS = {
    "assist-activate": ("Assist", {"command": "activate", "source": "remote"}),
    "assist-cancel": ("Assist", {"command": "cancel"}),
    "assist-toggle": ("Assist", {"command": "toggle", "source": "remote"}),
    "assist-prepare": ("Assist", {"command": "prepare"}),
    "assist-hold": ("Assist", {"command": "activate", "source": "remote", "mode": "hold"}),
    "assist-finish": ("Assist", {"command": "finish"}),
    "glance-expand": ("Glance", {"command": "expand"}),
    "glance-minimize": ("Glance", {"command": "minimize"}),
    "glance-dismiss": ("Glance", {"command": "dismiss"}),
    "glance-toggle": ("Glance", {"command": "toggle"}),
    "glance-tv-controls": ("Glance", {"command": "open", "experience": "tv-controls"}),
    "ambient-start": ("Ambient", {"command": "start", "reason": "remote"}),
    "ambient-stop": ("Ambient", {"command": "stop"}),
}


@pytest.mark.parametrize(("preset_id", "expected"), COMPONENT_PRESETS.items())
def test_each_component_preset_calls_execute_with_a_fixed_request(preset_id, expected):
    component, request = expected
    (preset,) = [p for p in load([presets.shipped_path()]) if p.id == preset_id]
    assert preset.ask == "", "nothing to choose: the request is fixed"
    call = preset.action["dbus"]
    name = f"org.bigscreen.{component}"
    assert call["service"] == call["interface"] == name
    assert call["path"] == f"/org/bigscreen/{component}"
    assert call["method"] == "Execute"
    (text,) = call["args"]
    assert json.loads(text) == {"id": "{id}", **request}
    spec = parse_action(build(preset, ""), preset_id)
    assert spec.signature == "s"


def test_the_component_presets_are_not_given_to_any_button_by_default():
    example = tomllib.loads((ROOT / "config" / "config.example.toml").read_text())
    for buttons in (presets.default_buttons(), example["buttons"]):
        assert '"dbus":' not in json.dumps(buttons)
    assert "state" not in example


def test_a_dbus_action_is_described_by_its_preset_or_its_method():
    preset = load([presets.shipped_path()])
    (expand,) = [p for p in preset if p.id == "glance-expand"]
    assert describe(dict(expand.action), preset, {})["preset"] == "glance-expand"
    other = {"dbus": {**expand.action["dbus"], "method": "Other"}}
    assert describe(other, preset, {})["label"] == "D-Bus: Other on org.bigscreen.Glance"
    assert describe({"dbus": {"method": 3}}, preset, {})["label"] == "Set in the file"
