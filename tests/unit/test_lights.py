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


SERVICE = {**CONFIG, "ledfx_service": "ledfx.service", "ledfx_start_wait_s": 1}


def run_service(old, new, answers=(PAUSED,)):
    """Apply old -> new with `ledfx_service` set. `answers` is what LedFx's API gives, read after
    read (the last one from then on). Returns everything done, in order."""
    done = []
    answers = list(answers)

    def send(url, method, body=None):
        if url == LEDFX[0]:
            done.append("unpause")
        elif "componentstate" in (body or {}):
            done.append("hyperhdr on" if body["componentstate"]["state"] else "hyperhdr off")

    def fetch(url):
        assert url == "http://l/api/virtuals"
        done.append("read")
        return answers.pop(0) if len(answers) > 1 else answers[0]

    lights.Lights(
        SERVICE,
        send=send,
        fetch=fetch,
        sleep=lambda seconds: None,
        unit=lambda verb, unit: done.append(f"{verb} {unit}"),
        flag=lambda on: done.append("flag on" if on else "flag off"),
    ).apply(old, new)
    return done


def test_with_a_service_ledfx_is_started_waited_for_and_unpaused():
    assert run_service("hyperhdr", "ledfx", [None, None, PAUSED]) == [
        "hyperhdr off",
        "flag on",
        "start ledfx.service",
        "read",
        "read",
        "read",
        "unpause",
    ]


def test_with_a_service_a_playing_ledfx_is_not_toggled():
    assert run_service("hyperhdr", "ledfx", [PLAYING])[-2:] == ["start ledfx.service", "read"]


def test_with_a_service_ledfx_is_stopped_not_paused():
    assert run_service("ledfx", "hyperhdr") == ["flag off", "stop ledfx.service", "hyperhdr on"]
    assert run_service("ledfx", "off") == ["flag off", "stop ledfx.service"]


def test_with_a_service_ledfx_is_stopped_on_every_change_without_asking_it():
    # It is started again (paused) by a wake, whatever the remembered state says.
    assert run_service(None, "hyperhdr") == ["flag off", "stop ledfx.service", "hyperhdr on"]
    assert run_service("hyperhdr", "off") == ["hyperhdr off", "flag off", "stop ledfx.service"]


def test_with_a_service_that_never_answers_nothing_is_toggled(capsys):
    done = run_service("hyperhdr", "ledfx", [None])
    assert done[:3] == ["hyperhdr off", "flag on", "start ledfx.service"]
    assert done[3:] == ["read"] * 4  # 1 second, a read every 0.25 s
    assert "ledfx.service did not answer on http://l/api/virtuals" in capsys.readouterr().err


def test_an_empty_service_name_keeps_the_pause():
    sent = []
    config = {**CONFIG, "ledfx_service": " "}
    lights.Lights(
        config,
        send=lambda url, method, body=None: sent.append((url, method)),
        fetch=lambda url: PLAYING,
        sleep=lambda seconds: None,
        unit=lambda verb, unit: sent.append((verb, unit)),
        flag=lambda on: sent.append(("flag", on)),
    ).apply("ledfx", "hyperhdr")
    assert sent == [("http://l/api/virtuals", "PUT"), ("http://h/json-rpc", "POST")]


def test_the_flag_is_made_and_removed_under_the_runtime_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    flag = tmp_path / "bigscreen-remote" / "lights-ledfx"
    assert lights.flag_path() == flag
    lights.set_flag(True)
    lights.set_flag(True)
    assert flag.exists()
    lights.set_flag(False)
    lights.set_flag(False)
    assert not flag.exists()


def test_the_flag_falls_back_to_the_users_run_folder(monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.setattr(lights.os, "getuid", lambda: 1234)
    assert str(lights.flag_path()) == "/run/user/1234/bigscreen-remote/lights-ledfx"


def test_a_flag_that_cannot_be_written_is_reported_without_raising(tmp_path, monkeypatch, capsys):
    (tmp_path / "bigscreen-remote").write_text("a file where the folder should be")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    lights.set_flag(True)
    assert "lights-ledfx" in capsys.readouterr().err


class Ran:
    def __init__(self, returncode, stderr=""):
        self.returncode = returncode
        self.stderr = stderr


def test_systemctl_runs_the_user_manager(monkeypatch, capsys):
    seen = []

    def run_(argv, **options):
        seen.append((argv, options["timeout"], options["check"]))
        return Ran(0)

    monkeypatch.setattr(lights.subprocess, "run", run_)
    lights.systemctl("start", "ledfx.service")
    assert seen == [(["systemctl", "--user", "start", "ledfx.service"], lights.SYSTEMCTL_TIMEOUT_S, False)]
    assert capsys.readouterr().err == ""


def test_systemctl_reports_a_failure_without_raising(monkeypatch, capsys):
    monkeypatch.setattr(lights.subprocess, "run", lambda argv, **options: Ran(5, "Unit x not found.\n"))
    lights.systemctl("stop", "x.service")
    assert "lights: systemctl stop x.service: Unit x not found." in capsys.readouterr().err

    def missing(argv, **options):
        raise FileNotFoundError("systemctl")

    monkeypatch.setattr(lights.subprocess, "run", missing)
    lights.systemctl("stop", "x.service")
    assert "lights: systemctl stop x.service: systemctl" in capsys.readouterr().err


def test_a_quiet_read_says_nothing_when_unreachable(monkeypatch, capsys):
    def urlopen(req, timeout):
        raise lights.urllib.error.URLError("connection refused")

    monkeypatch.setattr(lights.urllib.request, "urlopen", urlopen)
    assert lights.read_json("http://l/api/virtuals", quiet=True) is None
    assert capsys.readouterr().err == ""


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
