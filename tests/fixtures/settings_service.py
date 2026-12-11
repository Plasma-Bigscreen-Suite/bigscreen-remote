"""The daemon's settings service on its own, for driving the settings app in tests and pictures.

Serves the real `org.bigscreen.Remote.Settings` interface, backed by the real `Settings`, for the
config folder given, on the session bus this process finds: run it under `dbus-run-session`,
never on a desktop's own bus. No remote, CEC adapter or KWin is touched. The key the app asks
for when a button is added is given with `--capture KEY` (none: the app waits until it gives up).

    python tests/fixtures/settings_service.py CONFIG_DIR [--apps DIR] [--capture KEY_NAME]

It prints "ready" once the name is taken, and runs until it is stopped.
"""

import argparse
import asyncio
from pathlib import Path

from dbus_next.aio import MessageBus
from dbus_next.constants import NameFlag, RequestNameReply

from bigscreen_remote import presets
from bigscreen_remote.adapters.dbus_api import NAME, PATH, SettingsInterface
from bigscreen_remote.settings import Settings


class Router:
    """Stands in for the daemon's router: lends the next key press to the app."""

    def __init__(self, key: str) -> None:
        self.key = key

    def capture(self, listener) -> None:
        if self.key:
            asyncio.get_running_loop().call_later(0.2, listener, self.key)

    def cancel_capture(self) -> None:
        pass


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("config_dir", type=Path)
    parser.add_argument("--apps", type=Path, help="a folder with applications/*.desktop")
    parser.add_argument("--capture", default="", help="the key name a capture answers with")
    parser.add_argument("--active-app", default="", help="the app ID reported as open now")
    args = parser.parse_args()
    folder = args.config_dir
    settings = Settings(
        config_path=folder / "config.toml",
        lights_path=folder / "lights.toml",
        preset_paths=[presets.shipped_path(), folder / "presets.toml"],
        app_dirs=[args.apps] if args.apps else [],
        reload=lambda: "",
        active_app=lambda: args.active_app or None,
    )
    bus = await MessageBus().connect()
    bus.export(PATH, SettingsInterface(settings, Router(args.capture)))
    if await bus.request_name(NAME, NameFlag.DO_NOT_QUEUE) != RequestNameReply.PRIMARY_OWNER:
        raise SystemExit(f"{NAME} is taken on this bus")
    print("ready", flush=True)
    await bus.wait_for_disconnect()


if __name__ == "__main__":
    asyncio.run(main())
