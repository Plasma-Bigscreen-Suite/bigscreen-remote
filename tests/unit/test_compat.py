"""A config that release 0.4.1 accepted keeps its meaning.

tests/fixtures/decisions-0.4.1.json was recorded by running compat_scenarios.decisions with the
code of v0.4.1 (`git archive v0.4.1`), on that release's data/defaults.toml and example config
and on PER_APP."""

import json
from pathlib import Path

import pytest

from tests.fakes import FakeStates
from tests.unit.compat_scenarios import PER_APP, decisions

ROOT = Path(__file__).parents[2]
RECORDED = json.loads((ROOT / "tests" / "fixtures" / "decisions-0.4.1.json").read_text())
CONFIGS = {
    "defaults.toml": (ROOT / "src" / "bigscreen_remote" / "data" / "defaults.toml").read_text(),
    "config.example.toml": (ROOT / "config" / "config.example.toml").read_text(),
    "per-app": PER_APP,
}


@pytest.mark.parametrize("name", CONFIGS)
def test_the_router_decides_as_release_0_4_1_did(name):
    assert decisions(CONFIGS[name]) == RECORDED[name]


@pytest.mark.parametrize("name", CONFIGS)
def test_states_change_nothing_for_a_config_without_when(name):
    states = FakeStates(glance="passive", assist="listening")
    assert decisions(CONFIGS[name], states=states) == RECORDED[name]


def test_the_recording_covers_actions_holds_and_plain_keys():
    entries = [entry for recorded in RECORDED.values() for entry in recorded]
    assert any(entry["actions"] for entry in entries)
    assert any(entry["volume"] for entry in entries)
    assert any(entry["sink"] and not entry["actions"] for entry in entries)
    assert {entry["gesture"] for entry in entries} == {"tap", "hold", "repeat"}
