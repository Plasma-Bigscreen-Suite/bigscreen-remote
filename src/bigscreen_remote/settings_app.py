"""Opens the Remote Settings app, or brings back the copy that is already open.

The app is QML run by qml6, which starts a new copy every time. This is what its tile runs
instead, so there is only ever one."""

import contextlib
import os
import signal
from collections.abc import Callable, Iterable
from importlib import resources
from pathlib import Path

from dbus_next import Message, MessageType

SCRIPT_NAME = "bigscreen-remote-raise-settings"


def main_qml() -> Path:
    base = os.environ.get("XDG_DATA_HOME")
    data = Path(base) if base else Path.home() / ".local" / "share"
    return data / "bigscreen-remote" / "ui" / "Main.qml"


def running(main: Path, proc: Path = Path("/proc")) -> list[int]:
    """The process IDs of the copies of the app that are open."""
    pids = []
    for entry in proc.iterdir() if proc.is_dir() else ():
        if not entry.name.isdigit():
            continue
        try:
            argv = [os.fsdecode(arg) for arg in (entry / "cmdline").read_bytes().split(b"\0") if arg]
        except OSError:
            continue
        if argv and Path(argv[0]).name == "qml6" and str(main) in argv[1:]:
            pids.append(int(entry.name))
    return sorted(pids)


async def bring_back(bus) -> bool:
    """Have KWin put the app's window in front. Only KWin may do that on Wayland; an app cannot
    raise a window from outside. False if KWin did not take the script."""
    script = str(resources.files("bigscreen_remote").joinpath("kwin/raise-settings.js"))
    try:
        await _scripting(bus, "unloadScript", "s", [SCRIPT_NAME])
        loaded = await _scripting(bus, "loadScript", "ss", [script, SCRIPT_NAME])
        if loaded.message_type == MessageType.ERROR or loaded.body[0] < 0:
            return False
        await _scripting(bus, "start", "", [])
    except Exception:
        return False
    return True


def close(pids: Iterable[int], kill: Callable[[int, int], None] = os.kill) -> None:
    for pid in pids:
        with contextlib.suppress(ProcessLookupError):
            kill(pid, signal.SIGTERM)


async def _scripting(bus, member: str, signature: str, body: list):
    return await bus.call(
        Message(
            destination="org.kde.KWin",
            path="/Scripting",
            interface="org.kde.kwin.Scripting",
            member=member,
            signature=signature,
            body=body,
        )
    )
