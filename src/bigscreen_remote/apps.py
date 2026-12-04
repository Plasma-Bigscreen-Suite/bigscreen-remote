"""The applications installed on this machine, from their desktop files."""

import configparser
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class App:
    id: str  # the desktop file's ID, which is also what KWin reports for the app's windows
    name: str


def data_dirs(environ: Mapping[str, str]) -> list[Path]:
    """Where desktop files are looked for, the owner's own folder first."""
    home = Path(environ.get("HOME", "/"))
    dirs = [Path(environ.get("XDG_DATA_HOME") or home / ".local/share")]
    dirs += [
        Path(part)
        for part in (environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
        if part
    ]
    # A systemd user service does not always get the folders Flatpak adds to a login session.
    dirs += [home / ".local/share/flatpak/exports/share", Path("/var/lib/flatpak/exports/share")]
    return list(dict.fromkeys(dirs))


def installed(dirs: Iterable[Path]) -> list[App]:
    """Every application a launcher would show, sorted by name. An entry in an earlier folder
    replaces, or hides, the one with the same ID in a later folder."""
    seen: dict[str, App | None] = {}
    for folder in dirs:
        root = folder / "applications"
        for path in sorted(root.rglob("*.desktop")):
            app_id = "-".join(path.relative_to(root).with_suffix("").parts)
            if app_id not in seen:
                seen[app_id] = _read(path, app_id)
    return sorted((app for app in seen.values() if app is not None), key=lambda app: app.name.casefold())


def _read(path: Path, app_id: str) -> App | None:
    parser = configparser.RawConfigParser(strict=False, interpolation=None)
    parser.optionxform = str  # keys are case-sensitive
    try:
        parser.read_string(path.read_text())
        entry = parser["Desktop Entry"]
    except (OSError, UnicodeDecodeError, configparser.Error, KeyError):
        return None
    hidden = entry.get("Hidden", "false") == "true" or entry.get("NoDisplay", "false") == "true"
    if entry.get("Type") != "Application" or hidden or not entry.get("Name"):
        return None
    return App(app_id, entry["Name"])
