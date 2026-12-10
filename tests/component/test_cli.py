import asyncio
import os
import runpy
from pathlib import Path
from types import SimpleNamespace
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


# settings


class _Settings:
    """Stands in for the parts of the launcher that touch the system."""

    def __init__(self, monkeypatch, tmp_path, pids, brought_back=True):
        from bigscreen_remote import settings_app

        self.main = tmp_path / "ui" / "Main.qml"
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
        monkeypatch.delenv("QML_IMPORT_PATH", raising=False)
        self.bus = SimpleNamespace(disconnected=False)
        self.bus.disconnect = lambda: setattr(self.bus, "disconnected", True)
        self.started: list[tuple[str, list[str]]] = []
        self.closed: list[int] = []
        self.brought_back = brought_back

        async def session_bus():
            if isinstance(self.brought_back, Exception):
                raise self.brought_back
            return self.bus

        async def bring_back(bus):
            assert bus is self.bus
            return self.brought_back

        monkeypatch.setattr(settings_app, "main_qml", lambda: self.main)
        monkeypatch.setattr(settings_app, "running", lambda main: pids)
        monkeypatch.setattr(settings_app, "bring_back", bring_back)
        monkeypatch.setattr(settings_app, "close", lambda found: self.closed.extend(found))
        monkeypatch.setattr(cli, "session_bus", session_bus)
        monkeypatch.setattr(cli.os, "execvp", lambda file, argv: self.started.append((file, argv)))


def test_settings_starts_the_app_when_it_is_not_open(monkeypatch, tmp_path):
    rig = _Settings(monkeypatch, tmp_path, [])
    assert cli.main(["settings"]) == 0
    assert rig.started == [("qml6", ["qml6", str(rig.main)])]


def test_settings_finds_a_private_build_of_bigscreen_ui(monkeypatch, tmp_path):
    rig = _Settings(monkeypatch, tmp_path, [])
    qml = tmp_path / "data" / "bigscreen-suite" / "bigscreen-ui" / "lib" / "aarch64-linux-gnu" / "qml"
    (qml / "org" / "kde" / "bigscreen" / "ui").mkdir(parents=True)
    (qml / "org" / "kde" / "bigscreen" / "ui" / "qmldir").write_text("module org.kde.bigscreen.ui\n")
    assert cli.main(["settings"]) == 0
    assert rig.started == [("qml6", ["qml6", str(rig.main)])]
    assert os.environ["QML_IMPORT_PATH"] == str(qml)


def test_settings_leaves_the_import_path_without_a_private_build(monkeypatch, tmp_path):
    _Settings(monkeypatch, tmp_path, [])
    monkeypatch.setenv("QML_IMPORT_PATH", "/opt/qml")
    assert cli.main(["settings"]) == 0
    assert os.environ["QML_IMPORT_PATH"] == "/opt/qml"


def test_settings_brings_back_the_copy_that_is_open(monkeypatch, tmp_path):
    rig = _Settings(monkeypatch, tmp_path, [41])
    assert cli.main(["settings"]) == 0
    assert rig.started == []
    assert rig.bus.disconnected


@pytest.mark.parametrize("failure", [False, OSError("no session bus")])
def test_settings_starts_a_fresh_copy_when_the_open_one_cannot_be_brought_back(
    monkeypatch, tmp_path, failure
):
    rig = _Settings(monkeypatch, tmp_path, [41], brought_back=failure)
    assert cli.main(["settings"]) == 0
    assert rig.closed == [41]
    assert rig.started == [("qml6", ["qml6", str(rig.main)])]


def test_settings_close_ends_the_open_copies_and_starts_nothing(monkeypatch, tmp_path):
    rig = _Settings(monkeypatch, tmp_path, [41, 42])
    assert cli.main(["settings", "--close"]) == 0
    assert rig.closed == [41, 42]
    assert rig.started == []


def test_settings_without_qml6_says_so(monkeypatch, tmp_path, capsys):
    _Settings(monkeypatch, tmp_path, [])

    def missing(file, argv):
        raise FileNotFoundError(2, "No such file or directory", file)

    monkeypatch.setattr(cli.os, "execvp", missing)
    assert cli.main(["settings"]) == 1
    assert "qml6" in capsys.readouterr().err


async def test_session_bus_connects_to_the_session_bus(monkeypatch):
    made = []

    class Bus:
        def __init__(self, **options):
            made.append(options)

        async def connect(self):
            return self

    monkeypatch.setattr(cli, "MessageBus", Bus)
    assert isinstance(await cli.session_bus(), Bus)
    assert made == [{"bus_type": cli.BusType.SESSION}]


# update


def test_update_runs_with_this_install_and_says_what_it_did(monkeypatch, tmp_path, capsys):
    from bigscreen_remote import settings_app, update

    seen = {}

    def run(**options):
        seen.update(options)
        options["say"]("0.2.1 is the latest version")
        return False

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(update, "run", run)
    monkeypatch.setattr(settings_app, "running", lambda main: [5])
    assert cli.main(["update"]) == 0
    assert capsys.readouterr().out == "0.2.1 is the latest version\n"
    assert seen["installed"] == cli.__version__
    assert seen["latest"] is update.latest
    assert seen["get"] == tmp_path / "bigscreen-remote" / "get.sh"
    assert seen["app_open"]() is True


def test_update_reports_a_failure(monkeypatch, capsys):
    from bigscreen_remote import update

    def run(**options):
        raise OSError("Network is unreachable")

    monkeypatch.setattr(update, "run", run)
    assert cli.main(["update"]) == 1
    assert "Network is unreachable" in capsys.readouterr().err
