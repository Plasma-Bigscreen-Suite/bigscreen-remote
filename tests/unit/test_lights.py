"""The lights script in contrib/, loaded by path: it is not part of the package."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "contrib" / "lights" / "lights.py"
spec = importlib.util.spec_from_file_location("lights_script", SCRIPT)
lights = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lights)

CONFIG = {"hyperhdr": "http://h/json-rpc", "ledfx": "http://l/api", "wled": ["10.0.0.1", "10.0.0.2"]}
HYPER_ON = ("http://h/json-rpc", "POST", True)
HYPER_OFF = ("http://h/json-rpc", "POST", False)
LEDFX = ("http://l/api/virtuals", "PUT", None)


def run(old, new):
    sent = []

    def send(url, method, body=None):
        value = None
        if body is not None:
            value = body["componentstate"]["state"] if "componentstate" in body else body["on"]
        sent.append((url, method, value))

    lights.Lights(CONFIG, send=send, sleep=lambda seconds: None).apply(old, new)
    return sent


def test_first_run_starts_hyperhdr():
    assert run(None, "hyperhdr") == [HYPER_ON]


def test_hyperhdr_to_ledfx():
    assert run("hyperhdr", "ledfx") == [HYPER_OFF, LEDFX]


def test_ledfx_to_hyperhdr():
    assert run("ledfx", "hyperhdr") == [LEDFX, HYPER_ON]


def test_ledfx_to_off_pauses_ledfx_and_blanks_the_strips():
    assert run("ledfx", "off") == [
        LEDFX,
        ("http://10.0.0.1/json/state", "POST", False),
        ("http://10.0.0.2/json/state", "POST", False),
    ]


def test_off_to_hyperhdr_powers_the_strips_first():
    assert run("off", "hyperhdr") == [
        ("http://10.0.0.1/json/state", "POST", True),
        ("http://10.0.0.2/json/state", "POST", True),
        HYPER_ON,
    ]


def test_off_to_off_does_nothing():
    assert run("off", "off") == []


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    (tmp_path / "config" / "bigscreen-remote").mkdir(parents=True)
    (tmp_path / "config" / "bigscreen-remote" / "lights.toml").write_text(
        'hyperhdr = "http://h/json-rpc"\nledfx = "http://l/api"\nwled = []\nswitch_gap_s = 0\n'
    )
    sent = []
    monkeypatch.setattr(lights, "request", lambda url, method, body=None: sent.append((url, method)))
    monkeypatch.setattr(
        lights.Lights.__init__, "__defaults__", (lambda *a, **k: sent.append(a[:2]), lambda s: None)
    )
    return tmp_path


def test_cycle_remembers_the_state_between_runs(home, capsys):
    state = home / "state" / "bigscreen-remote" / "lights"
    for expected in ("hyperhdr", "ledfx", "hyperhdr"):
        assert lights.main(["cycle"]) == 0
        assert state.read_text() == expected + "\n"
    assert lights.main(["off"]) == 0
    assert state.read_text() == "off\n"
    assert lights.main(["cycle"]) == 0
    assert state.read_text() == "hyperhdr\n"
    assert "off -> hyperhdr" in capsys.readouterr().out


def test_a_damaged_state_file_is_treated_as_unknown(home):
    state = home / "state" / "bigscreen-remote" / "lights"
    state.parent.mkdir(parents=True)
    state.write_text("purple\n")
    assert lights.main(["cycle"]) == 0
    assert state.read_text() == "hyperhdr\n"


def test_missing_config_is_an_error(home, capsys):
    (home / "config" / "bigscreen-remote" / "lights.toml").unlink()
    assert lights.main(["cycle"]) == 1
    assert "lights.toml" in capsys.readouterr().err


def test_usage(capsys):
    assert lights.main([]) == 2
    assert lights.main(["dance"]) == 2
    assert "usage: lights cycle|off" in capsys.readouterr().err
