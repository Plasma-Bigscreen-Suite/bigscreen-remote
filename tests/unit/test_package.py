import re
from pathlib import Path

SOURCE = Path(__file__).parents[2] / "src" / "bigscreen_remote"


def test_version_is_a_string():
    import bigscreen_remote

    assert isinstance(bigscreen_remote.__version__, str)


def test_the_service_needs_no_graphical_module():
    """Only the settings app (ui/, a separate qml6 process) uses Qt Quick, Kirigami and KDE
    Bigscreen UI; the service runs on a television where they are missing."""
    graphical = re.compile(r"org\.kde\.bigscreen\.ui|org\.kde\.kirigami|PySide|PyQt|QtQuick|\bQtQml\b")
    found = [
        f"{path.relative_to(SOURCE)}: {line.strip()}"
        for path in sorted(SOURCE.rglob("*"))
        if path.is_file() and path.suffix in {".py", ".toml", ".js"}
        for line in path.read_text().splitlines()
        if graphical.search(line)
    ]
    assert found == []
