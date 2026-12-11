"""The bigscreen-remote command."""

import argparse
import asyncio
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from dbus_next.aio import MessageBus
from dbus_next.constants import BusType

from . import __version__, keycodes, settings_app, update
from .adapters.evdev_io import EvdevIO
from .config import ConfigError, DeviceConfig, load
from .daemon import Daemon
from .ports import InputEvent


def default_config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / "bigscreen-remote" / "config.toml"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bigscreen-remote", description="Air remote daemon for KDE Plasma Bigscreen."
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    run = commands.add_parser("run", help="run the daemon")
    run.add_argument("--config", type=Path, help="config file (default: %(default)s)")
    run.add_argument("--verbose", action="store_true", help="also log every CEC frame")
    check = commands.add_parser("check-config", help="check a config file and exit")
    check.add_argument("path", type=Path, nargs="?", help="config file (default: %(default)s)")
    keys = commands.add_parser("keys", help="print the key name of each button pressed on the remote")
    keys.add_argument("--config", type=Path, help="config file, for the remote's USB ID")
    keys.add_argument("--count", type=int, help="stop after this many presses")
    settings = commands.add_parser("settings", help="open the Remote Settings app, or bring it back")
    settings.add_argument("--close", action="store_true", help="close the app instead")
    commands.add_parser("update", help="install the latest release, if it is newer than this one")
    args = parser.parse_args(argv)

    if args.command == "check-config":
        path = args.path or default_config_path()
        return _guarded(path, lambda: _check(path))
    if args.command == "update":
        return _guarded(settings_app.main_qml(), _update)
    if args.command == "settings":
        return _guarded(settings_app.main_qml(), lambda: _settings(args.close))
    path = args.config or default_config_path()
    if args.command == "keys":
        return _guarded(path, lambda: _listen(path, args.count))
    level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s")
    return _guarded(path, lambda: asyncio.run(Daemon(path).run()))


def _guarded(path: Path, action) -> int:
    """Run a command and turn its failures into an exit code: 2 for a bad config, 1 for the rest."""
    try:
        action()
    except ConfigError as error:
        count = len(error.errors)
        print(f"{path}: {count} problem{'' if count == 1 else 's'}", file=sys.stderr)
        for line in error.errors:
            print(f"  {line}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    except (RuntimeError, OSError) as error:
        print(f"bigscreen-remote: {error}", file=sys.stderr)
        return 1
    return 0


def _update() -> None:
    main = settings_app.main_qml()
    update.run(
        installed=__version__,
        latest=update.latest,
        app_open=lambda: bool(settings_app.running(main)),
        get=main.parent.parent / "get.sh",
        environ=os.environ,
        say=lambda line: print(line, flush=True),
    )


async def session_bus():
    return await MessageBus(bus_type=BusType.SESSION).connect()


def _settings(close: bool) -> None:
    main = settings_app.main_qml()
    open_now = settings_app.running(main)
    if close:
        settings_app.close(open_now)
        return
    if open_now:
        if asyncio.run(_bring_back()):
            return
        # It cannot be brought to the front, so it would only be in the way of the new copy.
        settings_app.close(open_now)
    imports = settings_app.qml_import_path(os.environ)
    if imports:
        os.environ["QML_IMPORT_PATH"] = imports
    try:
        os.execvp("qml6", ["qml6", str(main)])
    except FileNotFoundError:
        raise RuntimeError("qml6 is not installed, so the Remote Settings app cannot open") from None


async def _bring_back() -> bool:
    try:
        bus = await session_bus()
    except Exception:
        return False
    try:
        return await settings_app.bring_back(bus)
    finally:
        bus.disconnect()


def _check(path: Path) -> None:
    load(path)
    print(f"OK: {path}")


def _listen(path: Path, count: int | None) -> None:
    device = load(path).device if path.exists() else DeviceConfig()
    asyncio.run(_keys(device, count))


async def _keys(device: DeviceConfig, count: int | None) -> None:
    done = asyncio.Event()
    seen = 0

    def on_event(event: InputEvent) -> None:
        nonlocal seen
        if event.type != keycodes.EV_KEY or event.value != 1:
            return
        print(f"{keycodes.name(event.code)} ({event.code}) on {io.names[event.device]}", flush=True)
        seen += 1
        if count is not None and seen >= count:
            done.set()

    io = EvdevIO(device, on_event=on_event, on_lost=lambda: None, grab=False)
    print(
        f"Listening to remote {device.vendor:04x}:{device.product:04x}. Press its buttons; Ctrl+C to stop.",
        flush=True,
    )
    print("If nothing appears, the daemon has the remote: systemctl --user stop bigscreen-remote", flush=True)
    tasks = {asyncio.ensure_future(io.run()), asyncio.ensure_future(done.wait())}
    try:
        finished, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in finished:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
