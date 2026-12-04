"""install.sh and uninstall.sh, run in a throwaway home with stand-ins for the system tools."""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]

FIXTURES = ROOT / "tests" / "fixtures"
HANDLER_DROPIN = "app-org.kde.plasma.bigscreen.inputhandler@.service.d"
HANDLER_UNITS = "app-org.kde.plasma.bigscreen.inputhandler@*.service"


class Home:
    def __init__(self, tmp_path: Path) -> None:
        self.home = tmp_path / "home"
        self.root = tmp_path / "root"
        self.stubs = tmp_path / "stubs"
        self.log = tmp_path / "calls.log"
        self.uinput = tmp_path / "uinput"
        for folder in (self.home, self.root, self.stubs):
            folder.mkdir()
        self.uinput.touch()
        for tool in ("python3", "systemctl", "busctl", "cec-client", "sudo", "qml6"):
            path = self.stubs / tool
            path.write_text((FIXTURES / "stub-tool.sh").read_text())
            path.chmod(0o755)
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{self.stubs}:/usr/bin:/bin",
            "STUB_LOG": str(self.log),
            "STUB_VENV_TOOL": str(FIXTURES / "stub-venv-tool.sh"),
            "BIGSCREEN_REMOTE_ROOT": str(self.root),
            "BIGSCREEN_REMOTE_UINPUT": str(self.uinput),
            "BIGSCREEN_REMOTE_GROUPS": "mediac input dialout",
        }
        self.config = self.home / ".config" / "bigscreen-remote" / "config.toml"
        self.unit = self.home / ".config" / "systemd" / "user" / "bigscreen-remote.service"
        self.data = self.home / ".local" / "share" / "bigscreen-remote"
        self.dropin = self.unit.parent / HANDLER_DROPIN / "bigscreen-remote.conf"

    def run(self, script: str, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["sh", str(ROOT / script), *args],
            env={**self.env, **env},
            capture_output=True,
            text=True,
            check=False,
        )

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


@pytest.fixture
def home(tmp_path):
    return Home(tmp_path)


def test_install_creates_venv_config_and_unit(home):
    result = home.run("install.sh")
    assert result.returncode == 0, result.stderr
    assert f"python3 -m venv {home.data}/venv" in home.calls()
    assert f"pip install --quiet --upgrade {ROOT}" in home.calls()
    assert home.config.read_text() == (ROOT / "config" / "config.example.toml").read_text()
    assert home.unit.read_text() == (ROOT / "systemd" / "bigscreen-remote.service").read_text()
    lights = home.home / ".local" / "bin" / "lights"
    assert os.access(lights, os.X_OK)
    assert f"bigscreen-remote check-config {home.config}" in home.calls()


def test_install_keeps_an_existing_config(home):
    home.config.parent.mkdir(parents=True)
    home.config.write_text("[timing]\nhold_ms = 700\n")
    assert home.run("install.sh").returncode == 0
    assert home.config.read_text() == "[timing]\nhold_ms = 700\n"


def test_install_twice_reuses_the_venv(home):
    home.run("install.sh")
    assert home.run("install.sh").returncode == 0
    assert sum(call.startswith("python3 -m venv") for call in home.calls()) == 1
    assert sum(call.startswith("pip install") for call in home.calls()) == 2


def test_install_keeps_bigscreens_input_handler_from_running(home):
    result = home.run("install.sh")
    assert home.dropin.read_text() == f"[Unit]\nConditionPathExists=!{home.data}\n"
    calls = home.calls()
    stop = f"systemctl --user stop {HANDLER_UNITS}"
    assert calls.index("systemctl --user daemon-reload") < calls.index(stop)
    assert calls.index(stop) < calls.index("systemctl --user restart bigscreen-remote.service")
    assert "Stopped Bigscreen's input handler" in result.stdout
    assert not any(call.startswith("busctl") for call in calls)


def test_install_enables_and_starts_the_unit(home):
    result = home.run("install.sh")
    calls = home.calls()
    assert calls.index("systemctl --user daemon-reload") < calls.index(
        "systemctl --user enable bigscreen-remote.service"
    )
    assert calls[-1] == "systemctl --user restart bigscreen-remote.service"
    assert "journalctl --user -u bigscreen-remote -f" in result.stdout


def test_install_no_start(home):
    result = home.run("install.sh", "--no-start")
    assert result.returncode == 0
    assert not any("enable" in call or "restart" in call for call in home.calls())
    assert "systemctl --user enable --now bigscreen-remote" in result.stdout


def test_install_reports_missing_uinput_access(home):
    home.uinput.chmod(0o444)
    if os.access(home.uinput, os.W_OK):
        pytest.skip("running as root: every file is writable")
    result = home.run("install.sh")
    assert result.returncode == 1
    assert "70-bigscreen-remote.rules /etc/udev/rules.d/" in result.stderr
    assert "udevadm trigger" in result.stderr
    assert home.calls() == ["python3 -c import sys; sys.exit(sys.version_info < (3, 12))"]


def test_install_reports_missing_input_group(home):
    result = home.run("install.sh", BIGSCREEN_REMOTE_GROUPS="mediac dialout")
    assert result.returncode == 1
    assert "usermod -aG input" in result.stderr
    assert not home.unit.exists()


def test_install_prints_sudo_commands_for_old_services_and_runs_none(home):
    for path in ("etc/systemd/system/cec-remote.service", "usr/lib/systemd/system-sleep/cec-tv"):
        (home.root / path).parent.mkdir(parents=True, exist_ok=True)
        (home.root / path).touch()
    result = home.run("install.sh")
    assert result.returncode == 0
    assert "sudo systemctl disable --now cec-remote.service cec.service" in result.stdout
    assert (
        "sudo rm -f /etc/systemd/system/cec-remote.service /usr/lib/systemd/system-sleep/cec-tv /run/cec.fifo"
        in result.stdout
    )
    assert not any(call.startswith("sudo") for call in home.calls())


def test_install_says_nothing_about_old_services_when_there_are_none(home):
    assert "sudo" not in home.run("install.sh").stdout


def test_install_disables_remote_lights_service_when_present(home):
    home.unit.parent.mkdir(parents=True)
    (home.unit.parent / "remote-lights.service").touch()
    result = home.run("install.sh")
    assert "systemctl --user disable --now remote-lights.service" in home.calls()
    assert "Stopped remote-lights.service" in result.stdout


def test_install_leaves_remote_lights_alone_when_absent(home):
    home.run("install.sh")
    assert not any("remote-lights" in call for call in home.calls())


def test_install_rejects_an_invalid_existing_config(home):
    result = home.run("install.sh", STUB_CHECK_EXIT="2")
    assert result.returncode == 1
    assert "Nothing was started" in result.stderr
    assert not home.unit.exists()
    assert not any(call.startswith("systemctl") for call in home.calls())


def test_install_source_option(home, tmp_path):
    result = home.run("install.sh", "--no-start", "--source", str(ROOT))
    assert result.returncode == 0
    assert f"pip install --quiet --upgrade {ROOT}" in home.calls()


@pytest.mark.parametrize("args", [["--bogus"], ["--source"]])
def test_install_rejects_bad_options(home, args):
    result = home.run("install.sh", *args)
    assert result.returncode == 2
    assert home.calls() == []


def test_install_help(home):
    result = home.run("install.sh", "--help")
    assert result.returncode == 0
    assert "--no-start" in result.stdout


def test_uninstall_reverses_it_and_keeps_the_config(home):
    home.run("install.sh")
    home.log.unlink()
    result = home.run("uninstall.sh")
    assert result.returncode == 0, result.stderr
    assert home.calls() == [
        "systemctl --user disable --now bigscreen-remote.service",
        "systemctl --user daemon-reload",
    ]
    assert not home.dropin.parent.exists()
    assert "comes back at the next login" in result.stdout
    assert not home.unit.exists()
    assert not home.data.exists()
    assert not (home.home / ".local" / "bin" / "lights").exists()
    assert home.config.exists()
    assert str(home.config.parent) in result.stdout


def test_unit_file_settings():
    unit = (ROOT / "systemd" / "bigscreen-remote.service").read_text()
    for line in (
        "Restart=on-failure",
        "NoNewPrivileges=true",
        "PartOf=graphical-session.target",
        "WantedBy=graphical-session.target plasma-workspace.target",
        "ExecStart=%h/.local/share/bigscreen-remote/venv/bin/bigscreen-remote run",
        "ExecReload=/bin/kill -HUP $MAINPID",
    ):
        assert line in unit.splitlines()


def test_unit_is_not_ordered_after_the_targets_that_start_it():
    """A target waits for what it wants, so waiting for that target in turn is a loop; systemd
    breaks a loop by not starting the service at all."""
    unit = (ROOT / "systemd" / "bigscreen-remote.service").read_text().splitlines()
    wanted_by = next(line for line in unit if line.startswith("WantedBy=")).removeprefix("WantedBy=").split()
    after = next(line for line in unit if line.startswith("After=")).removeprefix("After=").split()
    assert not set(after) & set(wanted_by)
    # graphical-session.target itself waits for plasma-workspace.target.
    assert "graphical-session.target" not in after
    assert after == ["graphical-session-pre.target", "plasma-core.target"]


def test_scripts_never_call_sudo():
    for script in ("install.sh", "uninstall.sh"):
        for line in (ROOT / script).read_text().splitlines():
            code = line.split("#")[0]
            assert "sudo" not in code or "echo" in code, f"{script}: {line}"


def test_install_adds_the_settings_app_and_its_tile(home):
    result = home.run("install.sh")
    assert result.returncode == 0, result.stderr
    ui = home.data / "ui"
    assert sorted(path.name for path in ui.iterdir()) == sorted(path.name for path in (ROOT / "ui").iterdir())
    entry = (
        (home.home / ".local/share/applications/bigscreen-remote-settings.desktop").read_text().splitlines()
    )
    assert "Name=Remote Settings" in entry
    assert f'Exec=qml6 "{ui}/Main.qml"' in entry
    assert "X-KDE-FormFactors=mediacenter" in entry


def test_install_replaces_an_older_copy_of_the_app(home):
    home.run("install.sh")
    (home.data / "ui" / "Stale.qml").write_text("old")
    home.run("install.sh")
    assert not (home.data / "ui" / "Stale.qml").exists()


def test_install_warns_when_the_app_cannot_run(home):
    assert "qml6" not in home.run("install.sh").stderr
    home.stubs.joinpath("qml6").unlink()
    result = home.run("install.sh", PATH=f"{home.stubs}:/usr/bin:/bin")
    assert result.returncode == 0
    assert "qml6 is not installed" in result.stderr


def test_uninstall_removes_the_settings_app(home):
    home.run("install.sh")
    home.run("uninstall.sh")
    assert not (home.home / ".local/share/applications/bigscreen-remote-settings.desktop").exists()
    assert not (home.data / "ui").exists()
