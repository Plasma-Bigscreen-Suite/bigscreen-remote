import asyncio
import runpy
from pathlib import Path
from typing import ClassVar

import pytest

from bigscreen_remote import cli, keycodes
from bigscreen_remote.adapters.dbus_api import NameTaken
from bigscreen_remote.config import ConfigError
from tests.fake_evdev import EV_KEY, FakeEvdev


def test_check_config_ok(tmp_path, capsys):
    path = tmp_path / "config.toml"
    path.write_text("[timing]\nhold_ms = 700")
    assert cli.main(["check-config", str(path)]) == 0
    assert capsys.readouterr().out == f"OK: {path}\n"


def test_check_config_lists_every_error(tmp_path, capsys):
    path = tmp_path / "config.toml"
    path.write_text("[timing]\nhold_ms = 0\nbogus = 1")
    assert cli.main(["check-config", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.splitlines() == [
        f"{path}: 2 problems",
        "  timing.hold_ms: must be greater than 0",
        "  timing.bogus: unknown setting",
    ]


def test_check_config_uses_the_default_path(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "bigscreen-remote").mkdir()
    (tmp_path / "bigscreen-remote" / "config.toml").write_text("")
    assert cli.main(["check-config"]) == 0
    assert str(tmp_path / "bigscreen-remote" / "config.toml") in capsys.readouterr().out


def test_default_path_without_xdg_config_home(monkeypatch):
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert cli.default_config_path() == Path.home() / ".config" / "bigscreen-remote" / "config.toml"


class FakeDaemon:
    error: ClassVar[Exception | None] = None
    paths: ClassVar[list] = []

    def __init__(self, path):
        FakeDaemon.paths.append(path)

    async def run(self):
        if FakeDaemon.error is not None:
            raise FakeDaemon.error


@pytest.fixture
def fake_daemon(monkeypatch):
    FakeDaemon.error = None
    FakeDaemon.paths = []
    monkeypatch.setattr(cli, "Daemon", FakeDaemon)
    return FakeDaemon


def test_run_starts_the_daemon_with_the_config_path(tmp_path, fake_daemon):
    assert cli.main(["run", "--config", str(tmp_path / "c.toml")]) == 0
    assert fake_daemon.paths == [tmp_path / "c.toml"]


def test_run_with_bad_config_exits_2(fake_daemon, capsys):
    fake_daemon.error = ConfigError(["nope: unknown section"])
    assert cli.main(["run"]) == 2
    assert "nope: unknown section" in capsys.readouterr().err


def test_run_when_already_running_exits_1(fake_daemon, capsys):
    fake_daemon.error = NameTaken("org.bigscreen.Remote is taken")
    assert cli.main(["run"]) == 1
    assert "org.bigscreen.Remote is taken" in capsys.readouterr().err


def test_run_stopped_from_the_keyboard_exits_0(fake_daemon):
    fake_daemon.error = KeyboardInterrupt()
    assert cli.main(["run"]) == 0


def test_keys_prints_names(tmp_path, monkeypatch, capsys):
    evdev = FakeEvdev()
    kbd = evdev.add("/dev/input/event3", "XING WEI 2.4G")
    monkeypatch.setattr(cli, "EvdevIO", lambda device, **kw: cli_io(evdev, device, **kw))
    kbd.feed(EV_KEY, keycodes.code("KEY_COMPOSE"), 1)
    kbd.feed(EV_KEY, keycodes.code("KEY_COMPOSE"), 0)
    kbd.feed(EV_KEY, 0x2FF, 1)
    assert cli.main(["keys", "--count", "2", "--config", str(tmp_path / "missing.toml")]) == 0
    out = capsys.readouterr().out
    assert "KEY_COMPOSE (127) on XING WEI 2.4G" in out
    assert "0x2ff (767) on XING WEI 2.4G" in out
    assert out.count(" on XING WEI") == 2
    assert "systemctl --user stop bigscreen-remote" in out
    assert not kbd.grabbed


def cli_io(evdev, device, **options):
    from bigscreen_remote.adapters.evdev_io import EvdevIO

    return EvdevIO(device, evdev=evdev, rescan_s=0.01, **options)


def test_keys_output_is_flushed_line_by_line(tmp_path, monkeypatch):
    printed = []
    monkeypatch.setattr("builtins.print", lambda *args, **kwargs: printed.append(kwargs.get("flush")))
    evdev = FakeEvdev()
    evdev.add("/dev/input/event3", "XING WEI").feed(EV_KEY, 28, 1)
    monkeypatch.setattr(cli, "EvdevIO", lambda device, **kw: cli_io(evdev, device, **kw))
    assert cli.main(["keys", "--count", "1", "--config", str(tmp_path / "missing.toml")]) == 0
    assert printed == [True, True, True]


def test_keys_uses_the_configured_device(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.toml"
    path.write_text("[device]\nvendor = 0x1234\nproduct = 0x5678")
    evdev = FakeEvdev()
    other = evdev.add("/dev/input/event9", "Other remote", vendor=0x1234, product=0x5678)
    evdev.add("/dev/input/event3", "XING WEI").feed(EV_KEY, 28, 1)
    other.feed(EV_KEY, 28, 1)
    monkeypatch.setattr(cli, "EvdevIO", lambda device, **kw: cli_io(evdev, device, **kw))
    assert cli.main(["keys", "--count", "1", "--config", str(path)]) == 0
    assert "KEY_ENTER (28) on Other remote" in capsys.readouterr().out


def test_keys_with_a_broken_config_exits_2(tmp_path, capsys):
    path = tmp_path / "config.toml"
    path.write_text("nope = 1")
    assert cli.main(["keys", "--config", str(path)]) == 2
    assert "nope: unknown section" in capsys.readouterr().err


def test_keys_without_evdev_exits_1(tmp_path, monkeypatch, capsys):
    def no_evdev(device, **options):
        raise RuntimeError("python-evdev is not installed (it only exists on Linux)")

    monkeypatch.setattr(cli, "EvdevIO", no_evdev)
    assert cli.main(["keys", "--config", str(tmp_path / "missing.toml")]) == 1
    assert "python-evdev is not installed" in capsys.readouterr().err


def test_no_subcommand_prints_usage(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main([])
    assert exit_info.value.code == 2
    assert "usage: bigscreen-remote" in capsys.readouterr().err


def test_main_module_calls_cli(monkeypatch):
    monkeypatch.setattr(cli, "main", lambda: 7)
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("bigscreen_remote", run_name="__main__")
    assert exit_info.value.code == 7


def test_event_loop_is_left_closed(fake_daemon):
    cli.main(["run"])
    with pytest.raises(RuntimeError):
        asyncio.get_running_loop()


def test_run_logs_at_info_level_unless_verbose(fake_daemon, monkeypatch):
    levels = []
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **options: levels.append(options["level"]))
    assert cli.main(["run"]) == 0
    assert cli.main(["run", "--verbose"]) == 0
    assert levels == [cli.logging.INFO, cli.logging.DEBUG]
