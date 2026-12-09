"""[state.NAME] tables and a button's `when` list."""

import pytest

from bigscreen_remote.actions import CecSpec, DbusSpec
from bigscreen_remote.config import Binding, Condition, StateConfig, parse
from tests.unit.test_config import BOTH, errors_of

GLANCE = """
[state.glance]
service = "org.bigscreen.Glance"
path = "/org/bigscreen/Glance"
interface = "org.bigscreen.Glance"
property = "State"
"""
GLANCE_STATE = StateConfig("org.bigscreen.Glance", "/org/bigscreen/Glance", "org.bigscreen.Glance", "State")


def button(lines):
    return GLANCE + "\n[buttons.star]\nkey = 'KEY_F5'\n" + lines


def test_a_state_table_is_read():
    assert parse(GLANCE).states == {"glance": GLANCE_STATE}


def test_no_state_tables_means_no_states():
    assert parse("").states == {}


def test_a_when_list_is_read_in_order():
    config = parse(
        button(
            "when = [\n"
            "  { state = 'glance', equals = 'passive', tap = { cec = 'as' } },\n"
            "  { state = 'glance', in = ['fullscreen', 'interactive'], hold = { cec = 'mute' } },\n"
            "  { state = 'glance', equals = 'idle', tap = { cec = 'volup' }, repeat = true },\n"
            "]\n"
        )
    )
    (star,) = config.buttons.values()
    assert star.when == (
        Condition("glance", ("passive",), Binding((CecSpec("as"),), ())),
        Condition("glance", ("fullscreen", "interactive"), Binding((), (CecSpec("mute"),))),
        Condition("glance", ("idle",), Binding((CecSpec("volup"),), (), True)),
    )
    assert (star.global_, star.apps, star.default) == (None, {}, None)


def test_when_goes_with_global():
    config = parse(
        button(
            "global = { tap = { cec = 'volup' } }\n"
            "when = [{ state = 'glance', equals = 'x', tap = { cec = 'as' } }]"
        )
    )
    (star,) = config.buttons.values()
    assert star.global_ == Binding((CecSpec("volup"),), ())
    assert len(star.when) == 1


def test_when_goes_with_apps_and_default():
    config = parse(
        button(
            "default = { tap = { cec = 'volup' } }\n"
            "when = [{ state = 'glance', equals = 'x', tap = { cec = 'as' } }]\n"
            "apps.'org.kde.dolphin' = { tap = { cec = 'mute' } }\n"
        )
    )
    (star,) = config.buttons.values()
    assert star.default == Binding((CecSpec("volup"),), ())
    assert set(star.apps) == {"org.kde.dolphin"}
    assert len(star.when) == 1


def test_when_does_not_lift_the_rule_that_global_excludes_apps():
    text = button(
        "global = { tap = { cec = 'as' } }\ndefault = { tap = { cec = 'as' } }\n"
        "when = [{ state = 'glance', equals = 'x', tap = { cec = 'as' } }]"
    )
    assert errors_of(text) == [BOTH]


def test_a_dbus_action_in_a_when_entry():
    config = parse(
        button(
            "when = [{ state = 'glance', equals = 'passive', tap = { dbus = { "
            "service = 'org.bigscreen.Glance', "
            "path = '/org/bigscreen/Glance', interface = 'org.bigscreen.Glance', method = 'Execute', "
            'args = [\'{"id": "{id}", "command": "expand"}\'] } } }]'
        )
    )
    (star,) = config.buttons.values()
    (spec,) = star.when[0].binding.tap
    assert isinstance(spec, DbusSpec) and spec.args == ('{"id": "{id}", "command": "expand"}',)


@pytest.mark.parametrize(
    "lines,expected",
    [
        ("when = []", ["buttons.star.when: must be a list of at least one table"]),
        ("when = { state = 'glance' }", ["buttons.star.when: must be a list of at least one table"]),
        (
            "when = ['glance']",
            [
                "buttons.star.when[0]: must be a table such as "
                '{ state = "NAME", equals = "value", tap = ACTION }'
            ],
        ),
        (
            "when = [{ equals = 'x', tap = { cec = 'as' } }]",
            ["buttons.star.when[0].state: is required, the name of a [state.NAME] table"],
        ),
        (
            "when = [{ state = 1, equals = 'x', tap = { cec = 'as' } }]",
            ["buttons.star.when[0].state: is required, the name of a [state.NAME] table"],
        ),
        (
            "when = [{ state = 'tv', equals = 'x', tap = { cec = 'as' } }]",
            ["buttons.star.when[0].state: there is no [state.tv] table"],
        ),
        (
            "when = [{ state = 'glance', tap = { cec = 'as' } }]",
            ['buttons.star.when[0]: needs either equals = "value" or in = ["value", ...]'],
        ),
        (
            "when = [{ state = 'glance', equals = 'x', in = ['y'], tap = { cec = 'as' } }]",
            ['buttons.star.when[0]: needs either equals = "value" or in = ["value", ...]'],
        ),
        (
            "when = [{ state = 'glance', equals = 1, tap = { cec = 'as' } }]",
            ["buttons.star.when[0].equals: must be text"],
        ),
        (
            "when = [{ state = 'glance', in = [], tap = { cec = 'as' } }]",
            ["buttons.star.when[0].in: must be a list of at least one text value"],
        ),
        (
            "when = [{ state = 'glance', in = 'x', tap = { cec = 'as' } }]",
            ["buttons.star.when[0].in: must be a list of at least one text value"],
        ),
        (
            "when = [{ state = 'glance', in = ['x', 2], tap = { cec = 'as' } }]",
            ["buttons.star.when[0].in: must be a list of at least one text value"],
        ),
        ("when = [{ state = 'glance', equals = 'x' }]", ["buttons.star.when[0]: needs tap, hold or double"]),
        (
            "when = [{ state = 'glance', equals = 'x', tap = { cec = 'as' }, else = true }]",
            ["buttons.star.when[0].else: unknown setting"],
        ),
        (
            "when = [{ state = 'glance', equals = 'x', tap = { cec = 'as' } }, "
            "{ state = 'tv', equals = 'x' }]",
            [
                "buttons.star.when[1].state: there is no [state.tv] table",
                "buttons.star.when[1]: needs tap, hold or double",
            ],
        ),
        (
            "when = [{ state = 'glance', equals = 'x', tap = { dbus = { service = 'x' } } }]",
            [
                "buttons.star.when[0].tap.dbus.service: must be a D-Bus service name "
                "such as org.example.Service",
                "buttons.star.when[0].tap.dbus.path: is required",
                "buttons.star.when[0].tap.dbus.interface: is required",
                "buttons.star.when[0].tap.dbus.method: is required",
            ],
        ),
    ],
)
def test_a_wrong_when_list_is_reported(lines, expected):
    assert errors_of(button(lines)) == expected


def test_a_button_needs_some_binding_still():
    assert errors_of(button("")) == ["buttons.star: needs a global binding or per-app bindings"]


def test_a_state_named_in_when_with_a_wrong_table_is_reported_once():
    text = (
        "[state.glance]\nservice = 'org.bigscreen.Glance'\n"
        "[buttons.star]\nkey = 'KEY_F5'\nwhen = [{ state = 'glance', equals = 'x', tap = { cec = 'as' } }]"
    )
    assert errors_of(text) == [
        "state.glance.path: is required",
        "state.glance.interface: is required",
        "state.glance.property: is required",
    ]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("state = 1", ["state: must be a table"]),
        ("[state]\nglance = 1", ["state.glance: must be a table"]),
        (
            "[state.'']\nservice = 'a.b'\npath = '/'\ninterface = 'a.b'\nproperty = 'P'",
            ["state: the name of a state must not be empty"],
        ),
        (
            "[state.glance]\nservice = ':1.4'\npath = 'x'\ninterface = 'Glance'\n"
            "property = 'St.ate'\nbus = 'system'",
            [
                "state.glance.service: must be a D-Bus service name such as org.example.Service",
                "state.glance.path: must be a D-Bus object path such as /org/example/Service",
                "state.glance.interface: must be a D-Bus interface name such as org.example.Service",
                "state.glance.property: must be a D-Bus member name such as Execute",
                "state.glance.bus: unknown setting",
            ],
        ),
        (
            "[state.glance]",
            [f"state.glance.{key}: is required" for key in ("service", "path", "interface", "property")],
        ),
    ],
)
def test_a_wrong_state_table_is_reported(text, expected):
    assert errors_of(text) == expected


def test_the_first_entry_that_holds_wins_and_the_rest_falls_through():
    config = parse(
        button(
            "global = { tap = { cec = 'volup' } }\n"
            "when = [\n"
            "  { state = 'glance', equals = 'passive', tap = { cec = 'as' } },\n"
            "  { state = 'glance', in = ['passive', 'fullscreen'], tap = { cec = 'mute' } },\n"
            "]\n"
        )
    )
    (star,) = config.buttons.values()
    values = {}
    looked_up = []

    def state(name):
        looked_up.append(name)
        return values.get(name)

    assert star.binding_for(None, state).tap == (CecSpec("volup"),)
    values["glance"] = "passive"
    assert star.binding_for(None, state).tap == (CecSpec("as"),)
    values["glance"] = "fullscreen"
    assert star.binding_for(None, state).tap == (CecSpec("mute"),)
    values["glance"] = "PASSIVE"
    assert star.binding_for(None, state).tap == (CecSpec("volup"),)
    assert set(looked_up) == {"glance"}
    # Without a way to read states, no entry holds.
    assert star.binding_for(None).tap == (CecSpec("volup"),)


def test_a_button_with_only_when_has_no_binding_when_no_entry_holds():
    config = parse(button("when = [{ state = 'glance', equals = 'passive', tap = { cec = 'as' } }]"))
    (star,) = config.buttons.values()
    assert star.binding_for("org.kde.dolphin", lambda name: "idle") is None
    assert star.binding_for("org.kde.dolphin", lambda name: "passive").tap == (CecSpec("as"),)


def test_the_commented_example_in_the_example_config_works_once_uncommented():
    from pathlib import Path

    example = (Path(__file__).parents[2] / "config" / "config.example.toml").read_text()
    lines = example[example.index("# [state.glance]") :].splitlines()
    text = example + "\n" + "\n".join(line.removeprefix("# ").removeprefix("#") for line in lines)
    config = parse(text)
    (info,) = [button for button in config.buttons.values() if button.name == "info"]
    assert [(c.state, c.values) for c in info.when] == [("glance", ("passive",)), ("glance", ("fullscreen",))]
    commands = [c.binding.tap[0].args[0] for c in info.when]
    assert commands == ['{"id": "{id}", "command": "expand"}', '{"id": "{id}", "command": "minimize"}']
    assert info.binding_for(None, lambda name: "idle") is None
