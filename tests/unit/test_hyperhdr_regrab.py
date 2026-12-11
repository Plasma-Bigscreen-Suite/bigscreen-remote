"""The capture restart script in contrib/, loaded by path: it is not part of the package."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "contrib" / "lights" / "hyperhdr_regrab.py"
spec = importlib.util.spec_from_file_location("hyperhdr_regrab_script", SCRIPT)
regrab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(regrab)

URL = "http://h/json-rpc"
CONFIG = {"hyperhdr": URL, "regrab_wait_s": 3, "regrab_settle_s": 8}


def info(**enabled):
    return {"info": {"components": [{"name": name, "enabled": on} for name, on in enabled.items()]}}


ON = info(ALL=True, VIDEOGRABBER=True)


def run(answers, config=CONFIG):
    """`answers`: what `serverinfo` gives, read after read (the last one from then on)."""
    done = []
    answers = list(answers)

    def send(url, body):
        assert url == URL
        if body["command"] == "serverinfo":
            done.append("read")
            return answers.pop(0) if len(answers) > 1 else answers[0]
        assert body["componentstate"]["component"] == "VIDEOGRABBER"
        done.append("grabber on" if body["componentstate"]["state"] else "grabber off")
        return {"success": True}

    result = regrab.regrab(config, send=send, sleep=lambda seconds: done.append(f"sleep {seconds:g}"))
    return result, done


def test_the_grabber_is_switched_off_and_on_after_the_picture_settles():
    assert run([ON]) == (
        "video grabber restarted",
        ["read", "sleep 8", "read", "grabber off", "sleep 1", "grabber on"],
    )


def test_it_waits_for_hyperhdr_to_answer():
    result, done = run([None, {"info": {}}, ON])
    assert result == "video grabber restarted"
    assert done[:6] == ["read", "sleep 1", "read", "sleep 1", "read", "sleep 8"]


def test_it_gives_up_when_hyperhdr_never_answers():
    assert run([None]) == ("HyperHDR did not answer", ["read", "sleep 1"] * 3)


@pytest.mark.parametrize(
    "later",
    [info(ALL=False, VIDEOGRABBER=True), info(ALL=True, VIDEOGRABBER=False), info(ALL=True), None],
)
def test_a_hyperhdr_that_is_switched_off_is_left_alone(later):
    result, done = run([ON, later])
    assert result == "HyperHDR or its video grabber is off: left alone"
    assert done == ["read", "sleep 8", "read"]


@pytest.mark.parametrize(
    "answer",
    [None, [], {}, {"info": []}, {"info": {"components": "x"}}, {"info": {"components": [1, {"name": 1}]}}],
)
def test_components_of_something_else_is_empty(answer):
    assert regrab.components(answer) == {}


def test_components_reads_names_and_states():
    listed = [{"name": "ALL", "enabled": True}, {"name": "HDR", "enabled": "yes"}]
    assert regrab.components({"info": {"components": listed}}) == {"ALL": True}


class Response:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_call_posts_json_and_parses_the_answer(monkeypatch):
    seen = []

    def urlopen(req, timeout):
        seen.append((req.full_url, req.get_method(), json.loads(req.data), timeout))
        return Response(b'{"success": true}')

    monkeypatch.setattr(regrab.urllib.request, "urlopen", urlopen)
    assert regrab.call(URL, {"command": "serverinfo"}) == {"success": True}
    assert seen == [(URL, "POST", {"command": "serverinfo"}, regrab.TIMEOUT_S)]


def test_call_gives_none_when_unreachable_or_malformed(monkeypatch):
    def refused(req, timeout):
        raise OSError("connection refused")

    monkeypatch.setattr(regrab.urllib.request, "urlopen", refused)
    assert regrab.call(URL, {}) is None
    monkeypatch.setattr(regrab.urllib.request, "urlopen", lambda req, timeout: Response(b"nope"))
    assert regrab.call(URL, {}) is None


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "bigscreen-remote").mkdir()
    return tmp_path / "bigscreen-remote" / "lights.toml"


def test_main_reads_the_lights_config(home, monkeypatch, capsys):
    home.write_text(f'hyperhdr = "{URL}"\nregrab_settle_s = 0\n')
    seen = []
    monkeypatch.setattr(regrab, "regrab", lambda config: seen.append(config) or "video grabber restarted")
    assert regrab.main() == 0
    assert seen == [{"hyperhdr": URL, "regrab_settle_s": 0}]
    assert capsys.readouterr().out == "hyperhdr-regrab: video grabber restarted\n"


@pytest.mark.parametrize("text", [None, "hyperhdr = ", 'ledfx = "http://l/api"\n'])
def test_main_fails_without_a_usable_config(home, capsys, text):
    if text is not None:
        home.write_text(text)
    assert regrab.main() == 1
    assert "hyperhdr-regrab:" in capsys.readouterr().err
