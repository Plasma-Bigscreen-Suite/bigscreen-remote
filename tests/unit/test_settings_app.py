import signal
from pathlib import Path

from bigscreen_remote import settings_app
from tests.fake_dbus import FakeMessageBus, error, reply

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / "src" / "bigscreen_remote" / "kwin" / "raise-settings.js"


def process(proc, pid, *argv):
    folder = proc / str(pid)
    folder.mkdir(parents=True)
    (folder / "cmdline").write_bytes(b"\0".join(arg.encode() for arg in argv) + b"\0")


def test_main_qml_is_in_the_data_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert settings_app.main_qml() == tmp_path / "bigscreen-remote" / "ui" / "Main.qml"
    monkeypatch.delenv("XDG_DATA_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert settings_app.main_qml() == tmp_path / ".local/share/bigscreen-remote/ui/Main.qml"


def private_module(data):
    qml = data / "bigscreen-suite" / "bigscreen-ui" / "lib" / "x86_64-linux-gnu" / "qml"
    (qml / "org" / "kde" / "bigscreen" / "ui").mkdir(parents=True)
    (qml / "org" / "kde" / "bigscreen" / "ui" / "qmldir").write_text("module org.kde.bigscreen.ui\n")
    return qml


def test_qml_import_path_puts_the_private_build_first(tmp_path):
    qml = private_module(tmp_path)
    assert settings_app.qml_import_path({"XDG_DATA_HOME": str(tmp_path)}) == str(qml)
    environ = {"XDG_DATA_HOME": str(tmp_path), "QML_IMPORT_PATH": "/opt/qml"}
    assert settings_app.qml_import_path(environ) == f"{qml}:/opt/qml"


def test_qml_import_path_finds_the_private_build_in_home(tmp_path):
    qml = private_module(tmp_path / ".local" / "share")
    assert settings_app.qml_import_path({"HOME": str(tmp_path)}) == str(qml)


def test_qml_import_path_is_left_alone_without_a_private_build(tmp_path):
    # Installed with Qt (or not at all): nothing to add.
    assert settings_app.qml_import_path({"XDG_DATA_HOME": str(tmp_path)}) is None
    empty = tmp_path / "bigscreen-suite" / "bigscreen-ui" / "lib" / "x86_64-linux-gnu" / "qml"
    empty.mkdir(parents=True)
    assert settings_app.qml_import_path({"XDG_DATA_HOME": str(tmp_path), "QML_IMPORT_PATH": "/opt"}) is None


def test_qml_import_path_does_not_repeat_itself(tmp_path):
    qml = private_module(tmp_path)
    environ = {"XDG_DATA_HOME": str(tmp_path), "QML_IMPORT_PATH": f"{qml}:/opt/qml"}
    assert settings_app.qml_import_path(environ) is None


def test_running_finds_only_qml6_showing_this_app(tmp_path):
    main = tmp_path / "ui" / "Main.qml"
    proc = tmp_path / "proc"
    process(proc, 30, "/usr/bin/qml6", str(main))
    process(proc, 12, "qml6", str(main), "--", "--page", "lights")
    process(proc, 40, "/usr/bin/qml6", "/somewhere/else/Main.qml")
    process(proc, 41, "grep", str(main))
    process(proc, 42)
    (proc / "self").mkdir()
    (proc / "50").mkdir()  # went away between the listing and the read
    assert settings_app.running(main, proc) == [12, 30]


def test_running_without_proc_finds_nothing(tmp_path):
    assert settings_app.running(tmp_path / "Main.qml", tmp_path / "no-proc") == []


async def test_bring_back_loads_and_starts_the_kwin_script():
    bus = FakeMessageBus()
    bus.replies["loadScript"] = reply(3)
    assert await settings_app.bring_back(bus) is True
    assert bus.members() == ["unloadScript", "loadScript", "start"]
    path, name = bus.calls[1][1]
    assert name == settings_app.SCRIPT_NAME
    assert Path(path) == SCRIPT


def test_the_kwin_script_activates_the_window_by_its_title():
    script = SCRIPT.read_text()
    assert '"Remote Settings"' in script and "workspace.activeWindow" in script
    assert 'title: "Remote Settings"' in (ROOT / "ui" / "Main.qml").read_text()


async def test_bring_back_says_so_when_kwin_will_not_take_the_script():
    for answer in (reply(-1), error(), RuntimeError("no KWin")):
        bus = FakeMessageBus()
        bus.replies["loadScript"] = answer
        assert await settings_app.bring_back(bus) is False


def test_close_ends_each_copy_and_ignores_one_that_is_gone():
    sent = []

    def kill(pid, sig):
        sent.append((pid, sig))
        if pid == 7:
            raise ProcessLookupError

    settings_app.close([7, 8], kill)
    assert sent == [(7, signal.SIGTERM), (8, signal.SIGTERM)]
