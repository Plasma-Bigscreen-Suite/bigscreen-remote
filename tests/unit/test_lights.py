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


def run(old, new, ledfx=None):
    """Apply old -> new. `ledfx` is what reading LedFx gives: a dict, or None when it fails."""
    sent = []
    read = []

    def send(url, method, body=None):
        value = None
        if body is not None:
            value = body["componentstate"]["state"] if "componentstate" in body else body["on"]
        sent.append((url, method, value))

    def fetch(url):
        read.append(url)
        return ledfx

    lights.Lights(CONFIG, send=send, fetch=fetch, sleep=lambda seconds: None).apply(old, new)
    assert set(read) <= {"http://l/api/virtuals"}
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


PAUSED, PLAYING = {"paused": True}, {"paused": False}


def test_ledfx_restarted_paused_while_the_file_says_ledfx_is_not_unpaused():
    assert run("ledfx", "hyperhdr", PAUSED) == [HYPER_ON]


def test_ledfx_playing_while_the_file_says_hyperhdr_is_left_playing():
    assert run("hyperhdr", "ledfx", PLAYING) == [HYPER_OFF]


def test_ledfx_playing_while_the_file_says_hyperhdr_is_paused_on_off():
    assert run("hyperhdr", "off", PLAYING) == [
        HYPER_OFF,
        LEDFX,
        ("http://10.0.0.1/json/state", "POST", False),
        ("http://10.0.0.2/json/state", "POST", False),
    ]


def test_ledfx_playing_while_the_file_says_off_is_paused_on_cycle():
    assert run("off", "hyperhdr", PLAYING) == [
        LEDFX,
        ("http://10.0.0.1/json/state", "POST", True),
        ("http://10.0.0.2/json/state", "POST", True),
        HYPER_ON,
    ]


def test_ledfx_playing_after_boot_is_paused_before_hyperhdr_starts():
    assert run(None, "hyperhdr", PLAYING) == [LEDFX, HYPER_ON]


def test_paused_ledfx_is_started_once():
    assert run("hyperhdr", "ledfx", PAUSED) == [HYPER_OFF, LEDFX]


def test_playing_ledfx_is_paused_once():
    assert run("ledfx", "hyperhdr", PLAYING) == [LEDFX, HYPER_ON]


def test_off_to_off_leaves_a_paused_ledfx_alone():
    assert run("off", "off", PAUSED) == []


@pytest.mark.parametrize("answer", [None, {}, {"paused": "yes"}, {"status": "success"}, ["paused"]])
def test_an_unreadable_ledfx_falls_back_to_the_remembered_state(answer):
    assert run("hyperhdr", "ledfx", answer) == [HYPER_OFF, LEDFX]
    assert run("ledfx", "hyperhdr", answer) == [LEDFX, HYPER_ON]
    assert run("ledfx", "off", answer)[0] == LEDFX
    assert run("off", "hyperhdr", answer)[-1] == HYPER_ON
    assert LEDFX not in run("off", "hyperhdr", answer)


class Response:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_read_json_returns_the_parsed_body(monkeypatch):
    seen = []

    def urlopen(req, timeout):
        seen.append((req.full_url, req.get_method(), timeout))
        return Response(b'{"status": "success", "paused": true, "virtuals": {}}')

    monkeypatch.setattr(lights.urllib.request, "urlopen", urlopen)
    assert lights.read_json("http://l/api/virtuals") == {
        "status": "success",
        "paused": True,
        "virtuals": {},
    }
    assert seen == [("http://l/api/virtuals", "GET", lights.TIMEOUT_S)]


@pytest.mark.parametrize("body", [b"not json", b"\xff\xfe", b""])
def test_read_json_gives_none_for_a_malformed_body(monkeypatch, capsys, body):
    monkeypatch.setattr(lights.urllib.request, "urlopen", lambda req, timeout: Response(body))
    assert lights.read_json("http://l/api/virtuals") is None
    assert "lights: http://l/api/virtuals:" in capsys.readouterr().err


def test_read_json_gives_none_when_unreachable(monkeypatch, capsys):
    def urlopen(req, timeout):
        raise lights.urllib.error.URLError("connection refused")

    monkeypatch.setattr(lights.urllib.request, "urlopen", urlopen)
    assert lights.read_json("http://l/api/virtuals") is None
    assert "connection refused" in capsys.readouterr().err


def test_request_reports_errors_without_raising(monkeypatch, capsys):
    def urlopen(req, timeout):
        raise OSError("no route")

    monkeypatch.setattr(lights.urllib.request, "urlopen", urlopen)
    lights.request("http://h/json-rpc", "POST", {"x": 1})
    assert "lights: http://h/json-rpc: no route" in capsys.readouterr().err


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
    monkeypatch.setattr(lights, "read_json", lambda url: None)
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
