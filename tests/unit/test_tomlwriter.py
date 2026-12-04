import tomllib
from pathlib import Path

import pytest

from bigscreen_remote.tomlwriter import dumps

ROOT = Path(__file__).parents[2]


def round_trip(data):
    return tomllib.loads(dumps(data))


def test_scalars_and_lists():
    data = {"a": "text", "b": True, "c": False, "d": 3, "e": 1.5, "f": [1, 2], "g": ["x", ["y"]], "h": []}
    assert round_trip(data) == data


def test_strings_are_escaped():
    data = {"s": 'quote " backslash \\ newline \n tab \t bell \x07 é'}
    assert round_trip(data) == data


def test_tables_become_headers_and_scalars_come_first():
    text = dumps({"t": {"x": 1, "u": {"y": 2}}, "top": 0})
    assert text == "top = 0\n\n[t]\nx = 1\n\n[t.u]\ny = 2\n"


def test_keys_are_quoted_when_needed():
    data = {"apps": {"org.kde.dolphin": {"a": 1}, "has space": {"b": 2}, "": {"c": 3}, 'q"': {"d": 4}}}
    assert round_trip(data) == data
    assert '[apps."org.kde.dolphin"]' in dumps(data)


def test_tables_inside_lists_are_inline():
    data = {"tap": [{"keys": ["KEY_A"]}, {"command": ["x", "y"], "timeout_s": 2.5}], "one": [{}]}
    assert round_trip(data) == data


def test_a_table_holding_only_tables_gets_no_header():
    assert dumps({"buttons": {"a": {"key": "KEY_A"}}}) == '[buttons.a]\nkey = "KEY_A"\n'


def test_an_empty_table_keeps_its_header():
    assert round_trip({"a": {}, "b": {"c": {}}}) == {"a": {}, "b": {"c": {}}}


def test_the_example_config_round_trips():
    data = tomllib.loads((ROOT / "config" / "config.example.toml").read_text())
    assert round_trip(data) == data


def test_empty():
    assert dumps({}) == ""


@pytest.mark.parametrize("value", [None, object(), {"k": None}, [None], float("nan"), float("inf")])
def test_other_types_are_refused(value):
    with pytest.raises(TypeError):
        dumps({"a": value})


def test_keys_must_be_text():
    with pytest.raises(TypeError):
        dumps({1: "a"})


def test_deep_tables_can_be_written_inline():
    data = {"buttons": {"a": {"key": "KEY_A", "global": {"tap": {"keys": ["KEY_B"]}}}}}
    text = dumps(data, inline_depth=3)
    assert text == '[buttons.a]\nkey = "KEY_A"\nglobal = { tap = { keys = ["KEY_B"] } }\n'
    assert tomllib.loads(text) == data
