"""install.sh and uninstall.sh, run in a throwaway home with stand-ins for the system tools."""

import hashlib
import os
import shutil
import subprocess
import tarfile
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
        for tool in ("python3", "systemctl", "busctl", "cec-client", "sudo", "qml6", "qtpaths6"):
            path = self.stubs / tool
            path.write_text((FIXTURES / "stub-tool.sh").read_text())
            path.chmod(0o755)
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{self.stubs}:/usr/bin:/bin:/sbin",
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


def test_install_turns_on_the_nightly_update(home):
    result = home.run("install.sh")
    assert result.returncode == 0, result.stderr
    for name in ("bigscreen-remote-update.service", "bigscreen-remote-update.timer"):
        assert (home.unit.parent / name).read_text() == (ROOT / "systemd" / name).read_text()
    assert (home.data / "get.sh").read_text() == (ROOT / "get.sh").read_text()
    assert not (home.data / "get.sh.new").exists()
    calls = home.calls()
    assert "systemctl --user enable --now bigscreen-remote-update.timer" in calls
    assert calls.index("systemctl --user daemon-reload") < calls.index(
        "systemctl --user enable --now bigscreen-remote-update.timer"
    )
    assert "installs new versions by itself" in result.stdout


def test_install_can_leave_the_nightly_update_off(home):
    result = home.run("install.sh", "--no-auto-update")
    assert result.returncode == 0, result.stderr
    assert "systemctl --user disable --now bigscreen-remote-update.timer" in home.calls()
    assert not any("enable --now bigscreen-remote-update" in call for call in home.calls())
    assert "installs new versions by itself" not in result.stdout


def test_uninstall_removes_the_nightly_update(home):
    home.run("install.sh")
    home.log.unlink()
    home.run("uninstall.sh")
    assert "systemctl --user disable --now bigscreen-remote-update.timer" in home.calls()
    assert not (home.unit.parent / "bigscreen-remote-update.timer").exists()
    assert not (home.unit.parent / "bigscreen-remote-update.service").exists()


@pytest.mark.parametrize("unit", ["bigscreen-remote-update.timer", "bigscreen-remote.service"])
def test_uninstall_keeps_installed_files_when_stopping_a_unit_fails(home, unit):
    assert home.run("install.sh").returncode == 0
    systemctl = home.stubs / "systemctl"
    original = systemctl.read_text()
    systemctl.write_text('#!/bin/sh\ncase "$*" in *"' + unit + '"*) exit 1 ;; esac\nexit 0\n')
    result = home.run("uninstall.sh")
    assert result.returncode != 0
    assert unit in result.stderr
    assert home.data.is_dir() and home.unit.is_file() and home.dropin.is_file()
    assert (home.data / "uninstall.sh").is_file()
    assert home.config.is_file()
    systemctl.write_text(original)
    assert home.run("uninstall.sh").returncode == 0
    assert not home.data.exists() and not home.unit.exists()
    assert home.config.is_file()


def test_the_installed_uninstaller_removes_everything_but_the_config(home):
    home.run("install.sh")
    result = subprocess.run(
        ["sh", str(home.data / "uninstall.sh")], env=home.env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert not home.data.exists() and not home.unit.exists()
    assert home.config.exists()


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
        "systemctl --user disable --now bigscreen-remote-update.timer",
        "systemctl --user disable --now bigscreen-remote.service",
        "bigscreen-remote settings --close",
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
    for script in ("install.sh", "uninstall.sh", "get.sh"):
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
    assert f'Exec="{home.data}/venv/bin/bigscreen-remote" settings' in entry
    assert f"Icon={ui}/icon.svg" in entry
    assert "X-KDE-FormFactors=mediacenter" in entry
    assert (ui / "icon.svg").read_text().startswith("<svg")


def test_install_closes_an_open_copy_of_the_app_so_the_new_one_is_used(home):
    home.run("install.sh")
    assert home.calls().count("bigscreen-remote settings --close") == 1


def test_install_takes_the_package_from_a_file_when_given_one(home, tmp_path):
    wheel = tmp_path / "bigscreen_remote-9.9.9-py3-none-any.whl"
    wheel.touch()
    result = home.run("install.sh", "--package", str(wheel))
    assert result.returncode == 0, result.stderr
    assert f"pip install --quiet --upgrade {wheel}" in home.calls()
    assert f"pip install --quiet --upgrade {ROOT}" not in home.calls()
    assert home.unit.exists()
    assert home.run("install.sh", "--package").returncode == 2


# get.sh: the one-line install


class Release:
    """A stand-in for GitHub: a `curl` that serves a release made up in a folder. It holds the
    files the release job attaches (the install files, the wheel and SHA256SUMS over them) and
    the source archive GitHub makes for every tag, which get.sh of 0.4.1 downloads."""

    def __init__(self, home: Home, tmp_path: Path, version: str = "v9.9.9") -> None:
        self.home = home
        self.served = tmp_path / "served"
        self.served.mkdir()
        tree = tmp_path / "tree" / f"bigscreen-remote-{version[1:]}"
        tree.mkdir(parents=True)
        (tree / "install.sh").write_text(
            'echo "install.sh $*" >> "$STUB_LOG"\nexit "${STUB_INSTALL_EXIT:-0}"\n'
        )
        self.tree = f"bigscreen-remote-{version[1:]}.tar.gz"
        self.wheel = f"bigscreen_remote-{version[1:]}-py3-none-any.whl"
        for name in (self.tree, f"{version}.tar.gz"):
            with tarfile.open(self.served / name, "w:gz") as archive:
                archive.add(tree, arcname=tree.name)
        (self.served / self.wheel).write_text("wheel")
        self.sign()
        curl = home.stubs / "curl"
        curl.write_text((FIXTURES / "stub-curl.sh").read_text())
        curl.chmod(0o755)
        self.env = {"STUB_SERVED": str(self.served), "STUB_LATEST": version, "TMPDIR": str(tmp_path)}

    def sign(self) -> None:
        """Writes SHA256SUMS over the attached files, as the release job does."""
        lines = [
            f"{hashlib.sha256((self.served / name).read_bytes()).hexdigest()}  {name}\n"
            for name in (self.tree, self.wheel)
        ]
        (self.served / "SHA256SUMS").write_text("".join(lines))

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        return self.home.run("get.sh", *args, **{**self.env, **env})


def urls(home: Home) -> list[str]:
    return [call.split()[-1] for call in home.calls() if call.startswith("curl")]


def test_get_installs_the_latest_release(home, tmp_path):
    release = Release(home, tmp_path)
    result = release.run()
    assert result.returncode == 0, result.stderr
    assert "Bigscreen Remote v9.9.9" in result.stdout
    (installed,) = [call for call in home.calls() if call.startswith("install.sh")]
    assert installed.startswith("install.sh --package ") and installed.endswith(release.wheel)
    assert urls(home) == [
        f"{NEW}/releases/latest",
        f"{NEW}/releases/download/v9.9.9/SHA256SUMS",
        f"{NEW}/releases/download/v9.9.9/{release.tree}",
        f"{NEW}/releases/download/v9.9.9/{release.wheel}",
    ]
    assert not list(tmp_path.glob("bigscreen-remote.*")), "the download folder is removed"


def test_get_passes_its_options_on_and_takes_a_chosen_version(home, tmp_path):
    release = Release(home, tmp_path, "v1.2.3")
    result = release.run("--no-start", BIGSCREEN_REMOTE_VERSION="v1.2.3", STUB_LATEST="")
    assert result.returncode == 0, result.stderr
    (installed,) = [call for call in home.calls() if call.startswith("install.sh")]
    assert installed.endswith(f"{release.wheel} --no-start")
    assert not any("releases/latest" in call for call in home.calls())


def test_get_stops_when_there_is_no_release_or_a_download_fails(home, tmp_path):
    release = Release(home, tmp_path)
    result = release.run(STUB_LATEST="")
    assert result.returncode == 1 and "latest release" in result.stderr
    result = release.run(BIGSCREEN_REMOTE_VERSION="v0.0.1")
    assert result.returncode == 1 and "v0.0.1" in result.stderr
    assert "nothing was installed" in result.stderr
    assert not any(call.startswith("install.sh") for call in home.calls())


@pytest.mark.parametrize("version", ["latest", "v1..2", "v.1", "1.2.", "v1.2.3;id", "../v1"])
def test_get_refuses_a_version_that_is_not_a_release(home, tmp_path, version):
    release = Release(home, tmp_path)
    result = release.run(BIGSCREEN_REMOTE_VERSION=version)
    assert result.returncode == 1 and "Not a release" in result.stderr
    assert not any(call.startswith("install.sh") for call in home.calls())


def test_get_runs_nothing_from_a_download_that_does_not_match_the_sums(home, tmp_path):
    release = Release(home, tmp_path)
    (release.served / release.tree).write_bytes(b"changed on the way")
    result = release.run()
    assert result.returncode == 1
    assert "do not match the SHA256SUMS of v9.9.9; nothing was installed" in result.stderr
    assert not any(call.startswith("install.sh") for call in home.calls())


def test_get_runs_nothing_when_the_wheel_does_not_match_the_sums(home, tmp_path):
    release = Release(home, tmp_path)
    (release.served / release.wheel).write_text("another wheel")
    result = release.run()
    assert result.returncode == 1 and "do not match" in result.stderr
    assert not any(call.startswith("install.sh") for call in home.calls())


def test_get_runs_nothing_that_the_sums_do_not_list(home, tmp_path):
    release = Release(home, tmp_path)
    sums = release.served / "SHA256SUMS"
    sums.write_text("".join(line for line in sums.read_text().splitlines(True) if "whl" not in line))
    result = release.run()
    assert result.returncode == 1
    assert f"{release.wheel} is not listed in the SHA256SUMS of v9.9.9" in result.stderr
    assert not any(call.startswith("install.sh") for call in home.calls())


def test_get_runs_nothing_from_a_release_without_sums(home, tmp_path):
    release = Release(home, tmp_path)
    (release.served / "SHA256SUMS").unlink()
    result = release.run()
    assert result.returncode == 1 and "Cannot download SHA256SUMS" in result.stderr
    assert urls(home)[-1].endswith("/SHA256SUMS"), "nothing else is downloaded"
    assert not any(call.startswith("install.sh") for call in home.calls())


def test_get_reports_a_failed_install(home, tmp_path):
    release = Release(home, tmp_path)
    assert release.run(STUB_INSTALL_EXIT="3").returncode == 3


RELEASE_FILES = ("install.sh", "uninstall.sh", "get.sh", "config", "contrib", "systemd", "ui", "udev")
NEW = "https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote"
OLD = "https://github.com/shreyasajj/bigscreen-remote"


def test_an_install_of_0_4_1_updates_to_this_release_and_keeps_updating(home, tmp_path):
    """The nightly update runs the installed get.sh with the new tag. An install of 0.4.1 has the
    get.sh of 0.4.1, which still names the repository's old address and downloads the tag's source
    archive; GitHub redirects that. The release it installs brings its own get.sh, so the next
    update asks the new address and checks the release's SHA256SUMS. The old get.sh is still
    being read by its shell when the install replaces it, so the install must not write into
    that file."""
    release = Release(home, tmp_path)
    source = tmp_path / "source" / "bigscreen-remote-9.9.9"
    source.mkdir(parents=True)
    for name in RELEASE_FILES:
        copy = shutil.copytree if (ROOT / name).is_dir() else shutil.copyfile
        copy(ROOT / name, source / name)
    for name in (release.tree, "v9.9.9.tar.gz"):
        with tarfile.open(release.served / name, "w:gz") as archive:
            archive.add(source, arcname=source.name)
    release.sign()
    home.data.mkdir(parents=True)
    installed = home.data / "get.sh"
    shutil.copyfile(FIXTURES / "get-v0.4.1.sh", installed)

    def update():
        home.log.unlink(missing_ok=True)
        result = subprocess.run(
            # The TV's sh is dash, which reads a script a block at a time as it goes.
            [shutil.which("dash") or "sh", str(installed)],
            env={**home.env, **release.env, "BIGSCREEN_REMOTE_VERSION": "v9.9.9"},
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        return urls(home)

    assert update() == [
        f"{OLD}/archive/refs/tags/v9.9.9.tar.gz",
        f"{OLD}/releases/download/v9.9.9/{release.wheel}",
    ]
    assert f"pip install --quiet --upgrade {tmp_path}" in "\n".join(home.calls())
    assert installed.read_text() == (ROOT / "get.sh").read_text()
    assert (home.data / "uninstall.sh").read_text() == (ROOT / "uninstall.sh").read_text()
    assert update() == [
        f"{NEW}/releases/download/v9.9.9/SHA256SUMS",
        f"{NEW}/releases/download/v9.9.9/{release.tree}",
        f"{NEW}/releases/download/v9.9.9/{release.wheel}",
    ]


def test_the_release_job_attaches_what_get_sh_downloads(home, tmp_path):
    """scripts/release-files.sh, as the release job runs it after building the wheel: get.sh
    then installs from exactly those files, with the real install.sh."""
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = "bigscreen_remote-9.9.9-py3-none-any.whl"
    (dist / wheel).write_text("wheel")
    (dist / "bigscreen_remote-9.9.9.tar.gz").write_text("sdist")
    made = subprocess.run(
        ["sh", str(ROOT / "scripts" / "release-files.sh"), "9.9.9", str(dist)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert made.returncode == 0, made.stderr
    assert sorted(path.name for path in dist.iterdir()) == sorted(
        ["SHA256SUMS", "bigscreen-remote-9.9.9.tar.gz", "bigscreen_remote-9.9.9.tar.gz", "get.sh", wheel]
    )
    assert (dist / "get.sh").read_text() == (ROOT / "get.sh").read_text()
    sums = {line.split()[1]: line.split()[0] for line in (dist / "SHA256SUMS").read_text().splitlines()}
    assert set(sums) == {path.name for path in dist.iterdir()} - {"SHA256SUMS"}
    for name, digest in sums.items():
        assert hashlib.sha256((dist / name).read_bytes()).hexdigest() == digest
    with tarfile.open(dist / "bigscreen-remote-9.9.9.tar.gz") as archive:
        names = archive.getnames()
    for name in RELEASE_FILES:
        assert f"bigscreen-remote-9.9.9/{name}" in names
    assert "bigscreen-remote-9.9.9/src" not in names and "bigscreen-remote-9.9.9/tests" not in names

    curl = home.stubs / "curl"
    curl.write_text((FIXTURES / "stub-curl.sh").read_text())
    curl.chmod(0o755)
    result = home.run("get.sh", STUB_SERVED=str(dist), STUB_LATEST="v9.9.9", TMPDIR=str(tmp_path))
    assert result.returncode == 0, result.stderr
    pip = [call for call in home.calls() if call.startswith("pip install --quiet --upgrade ")]
    assert len(pip) == 1 and pip[0].endswith(wheel)
    assert home.unit.exists() and (home.data / "uninstall.sh").exists()


@pytest.mark.parametrize("args", [[], ["9.9.9"], ["v9.9.9", "dist"], ["9..9", "dist"]])
def test_the_release_files_need_a_version_and_a_folder(tmp_path, args):
    result = subprocess.run(
        ["sh", str(ROOT / "scripts" / "release-files.sh"), *args],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert not (tmp_path / "dist").exists()


def test_get_refuses_an_address_that_is_not_the_repository(home, tmp_path):
    """The stand-in for GitHub answers only for the repository, so the tests above prove which
    address get.sh asks."""
    release = Release(home, tmp_path)
    stray = tmp_path / "stray.sh"
    stray.write_text((ROOT / "get.sh").read_text().replace("Plasma-Bigscreen-Suite/", "someone-else/"))
    result = subprocess.run(
        ["sh", str(stray)], env={**home.env, **release.env}, capture_output=True, text=True, check=False
    )
    assert result.returncode == 1 and "latest release" in result.stderr


@pytest.mark.parametrize("tool", ["curl", "tar", "sha256sum"])
def test_get_needs_curl_tar_and_sha256sum(home, tmp_path, tool):
    release = Release(home, tmp_path)
    bare = tmp_path / "bare"
    bare.mkdir()
    for name in ("sh", "curl", "tar", "sha256sum"):
        if name != tool:
            (bare / name).symlink_to(shutil.which(name, path=f"{home.stubs}:/usr/bin:/bin:/sbin"))
    result = release.run(PATH=str(bare))
    assert result.returncode == 1 and f"needs {tool}" in result.stderr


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


def bigscreen_ui(qml: Path) -> Path:
    module = qml / "org" / "kde" / "bigscreen" / "ui"
    module.mkdir(parents=True)
    (module / "qmldir").write_text("module org.kde.bigscreen.ui\n")
    return qml


def test_install_warns_when_bigscreen_ui_is_missing(home, tmp_path):
    result = home.run("install.sh", STUB_QT_QML=str(tmp_path / "qt-qml"))
    assert result.returncode == 0
    assert "KDE Bigscreen UI (org.kde.bigscreen.ui) is not installed" in result.stderr
    assert "The remote itself keeps working" in result.stderr
    assert "bigscreen-suite doctor" in result.stderr
    assert "systemctl --user restart bigscreen-remote.service" in home.calls()


def test_install_finds_bigscreen_ui_installed_with_qt(home, tmp_path):
    qml = bigscreen_ui(tmp_path / "qt-qml")
    result = home.run("install.sh", STUB_QT_QML=str(qml))
    assert result.returncode == 0
    assert "Bigscreen UI" not in result.stderr


def test_install_finds_a_private_build_of_bigscreen_ui(home):
    bigscreen_ui(home.home / ".local/share/bigscreen-suite/bigscreen-ui/lib/x86_64-linux-gnu/qml")
    result = home.run("install.sh")
    assert result.returncode == 0
    assert "Bigscreen UI" not in result.stderr


def test_install_finds_bigscreen_ui_on_the_import_path(home, tmp_path):
    qml = bigscreen_ui(tmp_path / "elsewhere")
    result = home.run("install.sh", QML_IMPORT_PATH=f"/nothing:{qml}")
    assert "Bigscreen UI" not in result.stderr


def test_uninstall_removes_the_settings_app(home):
    home.run("install.sh")
    home.run("uninstall.sh")
    assert not (home.home / ".local/share/applications/bigscreen-remote-settings.desktop").exists()
    assert not (home.data / "ui").exists()
