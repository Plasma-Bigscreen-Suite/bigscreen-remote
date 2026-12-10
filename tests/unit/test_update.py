import io
import subprocess
from pathlib import Path

import pytest

from bigscreen_remote import update

ROOT = Path(__file__).parents[2]


@pytest.mark.parametrize(
    ("one", "other", "expected"),
    [
        ("0.3.0", "0.2.1", True),
        ("0.2.1", "0.2.1", False),
        ("0.2.1", "0.3.0", False),
        ("0.10.0", "0.9.9", True),
        ("1.0", "0.9.9", True),
        ("1.0.0", "1.0", False),
        ("1.0.1", "1.0", True),
        ("0.3.0", "0.3.0.dev4+g1234", False),
        ("", "0.1.0", False),
    ],
)
def test_newer_compares_the_numbers(one, other, expected):
    assert update.newer(one, other) is expected


def test_latest_reads_the_tag_from_where_the_latest_release_page_leads():
    asked = []

    def opener(url, timeout):
        asked.append((url, timeout))
        page = io.BytesIO()
        page.url = "https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases/tag/v1.4.0"
        return page

    assert update.latest(opener) == "v1.4.0"
    assert asked == [("https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases/latest", 20)]


def test_latest_fails_when_there_is_no_release():
    def opener(url, timeout):
        page = io.BytesIO()
        page.url = "https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases"
        return page

    with pytest.raises(RuntimeError, match="latest release"):
        update.latest(opener)


class Rig:
    def __init__(self, tmp_path, *, installed="0.2.1", tag="v0.3.0", app_open=False, exit_code=0):
        self.get = tmp_path / "get.sh"
        self.get.write_text("")
        self.ran = []
        self.said = []
        self.exit_code = exit_code
        self.result = update.run(
            installed=installed,
            latest=lambda: tag,
            app_open=lambda: app_open,
            get=self.get,
            runner=self._runner,
            environ={"HOME": "/home/me"},
            say=self.said.append,
        )

    def _runner(self, argv, env, check):
        self.ran.append((argv, env, check))
        return subprocess.CompletedProcess(argv, self.exit_code)


def test_a_newer_release_is_installed_with_get_sh(tmp_path):
    rig = Rig(tmp_path)
    assert rig.result is True
    assert rig.ran == [
        (["sh", str(rig.get)], {"HOME": "/home/me", "BIGSCREEN_REMOTE_VERSION": "v0.3.0"}, False)
    ]
    assert rig.said == ["Installing v0.3.0 (0.2.1 is installed)"]


def test_nothing_is_done_when_this_is_the_latest(tmp_path):
    rig = Rig(tmp_path, tag="v0.2.1")
    assert rig.result is False
    assert rig.ran == []
    assert rig.said == ["0.2.1 is the latest version"]


def test_an_update_waits_while_the_settings_app_is_open(tmp_path):
    rig = Rig(tmp_path, app_open=True)
    assert rig.result is False
    assert rig.ran == []
    assert "Remote Settings is open" in rig.said[0]


def test_a_failed_install_is_an_error(tmp_path):
    with pytest.raises(RuntimeError, match=r"v0\.3\.0 failed"):
        Rig(tmp_path, exit_code=1)


def test_an_install_without_get_sh_cannot_update_itself(tmp_path):
    with pytest.raises(RuntimeError, match=r"get\.sh"):
        update.run(
            installed="0.2.1",
            latest=lambda: "v0.3.0",
            app_open=lambda: False,
            get=tmp_path / "missing.sh",
            runner=None,
            environ={},
            say=lambda line: None,
        )


def test_the_timer_runs_the_update_once_a_day_and_catches_up():
    timer = (ROOT / "systemd" / "bigscreen-remote-update.timer").read_text().splitlines()
    assert "OnCalendar=*-*-* 04:30:00" in timer
    assert "Persistent=true" in timer
    assert "WantedBy=timers.target" in timer
    service = (ROOT / "systemd" / "bigscreen-remote-update.service").read_text().splitlines()
    assert "Type=oneshot" in service
    assert "ExecStart=%h/.local/share/bigscreen-remote/venv/bin/bigscreen-remote update" in service


def test_a_failed_update_is_tried_again_a_few_times():
    """The timer catches up right after the computer starts or wakes, when the network may not
    be up yet."""
    service = (ROOT / "systemd" / "bigscreen-remote-update.service").read_text().splitlines()
    assert "Restart=on-failure" in service
    assert "RestartSec=5min" in service
    assert "StartLimitBurst=4" in service
    assert "StartLimitIntervalSec=1h" in service


REPOSITORY = "Plasma-Bigscreen-Suite/bigscreen-remote"


def test_every_address_names_the_repository_where_it_is_now():
    """The repository moved from shreyasajj; GitHub redirects the old address, but nothing here
    relies on that any more."""
    assert f"https://github.com/{REPOSITORY}/releases/latest" == update.LATEST
    get = (ROOT / "get.sh").read_text()
    assert f"\n    repo={REPOSITORY}\n" in get
    one_line = f"curl -fsSL https://github.com/{REPOSITORY}/releases/latest/download/get.sh | sh"
    assert one_line in get
    assert f"api.github.com/repos/{REPOSITORY}/releases/latest" in (ROOT / "ui" / "Backend.qml").read_text()
    # The About page, in the app's pages.
    assert one_line in (ROOT / "ui" / "App.qml").read_text()
    assert one_line in (ROOT / "README.md").read_text()
    for path in ("get.sh", "src/bigscreen_remote/update.py", "ui/Backend.qml", "ui/Main.qml", "ui/App.qml"):
        assert "shreyasajj" not in (ROOT / path).read_text(), path
