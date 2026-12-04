from pathlib import Path

from bigscreen_remote.apps import App, data_dirs, installed


def entry(folder: Path, name: str, body: str) -> None:
    path = folder / "applications" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[Desktop Entry]\n" + body)


def test_lists_applications_sorted_by_name(tmp_path):
    entry(tmp_path, "org.kde.kodi.desktop", "Type=Application\nName=Kodi\nName[de]=Kodi DE\n")
    entry(tmp_path, "a.desktop", "Type=Application\nName=apple\nExec=x %U\n")
    assert installed([tmp_path]) == [App("a", "apple"), App("org.kde.kodi", "Kodi")]


def test_skips_what_is_not_a_visible_application(tmp_path):
    entry(tmp_path, "hidden.desktop", "Type=Application\nName=H\nHidden=true\n")
    entry(tmp_path, "nodisplay.desktop", "Type=Application\nName=N\nNoDisplay=true\n")
    entry(tmp_path, "link.desktop", "Type=Link\nName=L\n")
    entry(tmp_path, "noname.desktop", "Type=Application\n")
    entry(tmp_path, "notes.txt", "Type=Application\nName=T\n")
    (tmp_path / "applications" / "broken.desktop").write_text("no section\n")
    (tmp_path / "applications" / "binary.desktop").write_bytes(b"\xff\xfe")
    assert installed([tmp_path]) == []


def test_the_first_folder_wins_even_to_hide_an_app(tmp_path):
    user, system = tmp_path / "user", tmp_path / "system"
    entry(user, "a.desktop", "Type=Application\nName=Mine\n")
    entry(user, "b.desktop", "Type=Application\nName=B\nHidden=true\n")
    entry(system, "a.desktop", "Type=Application\nName=Theirs\n")
    entry(system, "b.desktop", "Type=Application\nName=B\n")
    assert installed([user, system, tmp_path / "missing"]) == [App("a", "Mine")]


def test_subfolders_become_dashes_in_the_id(tmp_path):
    entry(tmp_path, "kde/app.desktop", "Type=Application\nName=Sub\n")
    assert installed([tmp_path]) == [App("kde-app", "Sub")]


def test_data_dirs_from_the_environment():
    environ = {"HOME": "/h", "XDG_DATA_HOME": "/data", "XDG_DATA_DIRS": "/a:/b:"}
    assert data_dirs(environ)[:3] == [Path("/data"), Path("/a"), Path("/b")]


def test_data_dirs_defaults_include_flatpak():
    dirs = data_dirs({"HOME": "/h"})
    assert dirs[:3] == [Path("/h/.local/share"), Path("/usr/local/share"), Path("/usr/share")]
    assert Path("/h/.local/share/flatpak/exports/share") in dirs
    assert Path("/var/lib/flatpak/exports/share") in dirs
    assert len(dirs) == len(set(dirs))
