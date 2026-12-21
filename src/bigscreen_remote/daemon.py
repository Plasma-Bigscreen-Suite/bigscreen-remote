"""Puts the parts together and keeps them running."""

import asyncio
import contextlib
import logging
import os
import shutil
import signal
from collections.abc import Callable, Sequence
from pathlib import Path

from dbus_next.aio import MessageBus
from dbus_next.constants import BusType

from . import presets
from .actions import ActionRunner
from .adapters.bus_calls import SessionCalls
from .adapters.dbus_api import NavigationInterface, RemoteInterface, SettingsInterface, serve
from .adapters.evdev_io import EvdevIO
from .adapters.kwin import KwinApps
from .adapters.sleep import SleepWatcher
from .adapters.states import BusStates
from .apps import data_dirs
from .cec.client import CecClient, client_argv
from .cec.frames import Frame
from .cec.tv import Tv
from .config import Config, ConfigError, load
from .ports import InputEvent
from .router import Router
from .settings import Settings

log = logging.getLogger(__name__)

RESUME_COMMAND_TIMEOUT_S = 10.0


async def session_bus():
    return await MessageBus(bus_type=BusType.SESSION).connect()


async def system_bus():
    return await MessageBus(bus_type=BusType.SYSTEM, negotiate_unix_fd=True).connect()


class AsyncioClock:
    def now(self) -> float:
        return asyncio.get_running_loop().time()

    def call_later(self, delay: float, fn: Callable[[], None]) -> asyncio.TimerHandle:
        return asyncio.get_running_loop().call_later(delay, fn)


class SubprocessRunner:
    """Runs button commands: detached, no shell, one at a time per button, killed when too slow."""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task] = {}

    def start(self, argv: Sequence[str], *, timeout_s: float, owner: str) -> bool:
        if owner in self._tasks:
            return False
        if shutil.which(argv[0]) is None:
            log.warning("Cannot run %s: program not found", argv[0])
            return False
        task = asyncio.ensure_future(self.run(argv, timeout_s))
        self._tasks[owner] = task
        task.add_done_callback(lambda _: self._tasks.pop(owner, None))
        return True

    async def run(self, argv: Sequence[str], timeout_s: float) -> None:
        try:
            process = await asyncio.create_subprocess_exec(
                *argv, stdin=asyncio.subprocess.DEVNULL, start_new_session=True
            )
        except OSError as error:
            log.warning("Cannot run %s: %s", argv[0], error)
            return
        try:
            await asyncio.wait_for(process.wait(), timeout_s)
        except TimeoutError:
            log.warning("%s still running after %g s; stopping it", argv[0], timeout_s)
            await self._kill(process)
        except asyncio.CancelledError:
            await self._kill(process)
            raise

    @staticmethod
    async def _kill(process: asyncio.subprocess.Process) -> None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        await process.wait()

    async def wait(self) -> None:
        await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)

    async def close(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        await self.wait()


class Daemon:
    def __init__(
        self,
        config_path: Path,
        *,
        io_factory=EvdevIO,
        client_factory=CecClient,
        client_argv: Callable[..., list[str]] = client_argv,
        session_bus_factory=session_bus,
        system_bus_factory=system_bus,
        mtime_poll_s: float = 2.0,
        suspend_settle_s: float = 1.0,
        resume_wait_s: float = 15.0,
    ) -> None:
        self.config_path = config_path
        self.io_factory = io_factory
        self.client_factory = client_factory
        self.client_argv = client_argv
        self.session_bus_factory = session_bus_factory
        self.system_bus_factory = system_bus_factory
        self.mtime_poll_s = mtime_poll_s
        self.suspend_settle_s = suspend_settle_s
        self.resume_wait_s = resume_wait_s
        self.ready = asyncio.Event()
        self.interface: RemoteInterface | None = None
        self.config: Config
        self._buses: list = []
        self._cec_up = asyncio.Event()
        self._background: set[asyncio.Task] = set()
        self._mtime: float | None = None

    async def run(self) -> None:
        """Run until SIGTERM or SIGINT. Raises if the config is bad at start, if another instance
        is running, or if the remote's input cannot be handled at all."""
        self.config = config = load(self.config_path)
        self._mtime = self._stat()
        loop = asyncio.get_running_loop()
        self.commands = SubprocessRunner()
        self.client = self.client_factory(
            self.client_argv(config.cec), on_frame=self._on_frame, on_state=self._on_bus_state
        )
        self.tv = Tv(
            self.client,
            cec=config.cec,
            wake=config.wake,
            clock=AsyncioClock(),
            on_nav_key=self._on_nav_key,
            on_change=self._on_tv_change,
        )
        self.apps = KwinApps()
        # Both wait for the session bus, which is opened further down and may be missing.
        self.calls = SessionCalls()
        self.states = BusStates(config.states)
        self.io = self.io_factory(config.device, on_event=self._on_event, on_lost=self._on_lost)
        self.router = Router(
            config,
            sink=self.io,
            tv=self.tv,
            apps=self.apps,
            actions=ActionRunner(
                sink=self.io, tv=self.tv, commands=self.commands, bus=self.calls, windows=self.apps
            ),
            clock=AsyncioClock(),
            states=self.states,
        )
        stop = asyncio.Event()
        tasks: list[asyncio.Task] = []
        try:
            await self._serve_session()
            loop.add_signal_handler(signal.SIGHUP, self.reload)
            for number in (signal.SIGTERM, signal.SIGINT):
                loop.add_signal_handler(number, stop.set)
            io_task = asyncio.create_task(self.io.run())
            stop_task = asyncio.create_task(stop.wait())
            tasks = [
                io_task,
                stop_task,
                asyncio.create_task(self.client.run()),
                asyncio.create_task(self._watch_sleep()),
                asyncio.create_task(self._watch_config()),
            ]
            self.tv.start()
            self.ready.set()
            log.info("Running with %s", self.config_path)
            await asyncio.wait({io_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
            if io_task.done():
                io_task.result()
        finally:
            await self._shutdown(tasks)

    def reload(self) -> str:
        """Load the config file again. Returns "" or, if the file is not usable, what is wrong
        with it; the running config is kept in that case."""
        self._mtime = self._stat()
        try:
            new = load(self.config_path)
        except ConfigError as error:
            for line in error.errors:
                log.error("%s: %s", self.config_path, line)
            log.error("Config not reloaded; keeping the running config")
            return str(error)
        old, self.config = self.config, new
        self.router.set_config(new)
        self.states.set_states(new.states)
        self.tv.set_config(new.cec, new.wake)
        if new.device != old.device:
            self.io.set_device(new.device)
        if (new.cec.client, new.cec.osd_name) != (old.cec.client, old.cec.osd_name):
            self.client.argv = self.client_argv(new.cec)
            self._spawn(self.client.restart())
        log.info("Config reloaded")
        return ""

    # Wiring

    def _on_event(self, event: InputEvent) -> None:
        self.router.handle(event)

    def _on_lost(self) -> None:
        self.router.release_all()

    def _on_frame(self, frame: Frame, outgoing: bool) -> None:
        self.tv.on_frame(frame, outgoing)

    def _on_bus_state(self, connected: bool) -> None:
        log.info("CEC %s", "connected" if connected else "disconnected")
        if connected:
            self._cec_up.set()
        self.tv.on_bus_state(connected)

    def _on_nav_key(self, code: int, down: bool) -> None:
        if down:
            self.io.press(code)
        else:
            self.io.release(code)

    def _on_tv_change(self) -> None:
        log.info("TV power %s, input %s", self.tv.power.value, self.tv.source.value)
        if self.interface is not None:
            self.interface.notify()

    # Parts that may be missing

    async def _serve_session(self) -> None:
        try:
            bus = await self.session_bus_factory()
        except Exception as error:
            log.warning(
                "No session bus (%s): no D-Bus service, no per-app bindings, no D-Bus actions "
                "and no state conditions",
                error,
            )
            return
        self._buses.append(bus)
        self.calls.attach(bus)
        interface = RemoteInterface(self.tv, self.apps, self.reload)
        folder = self.config_path.parent
        settings = Settings(
            config_path=self.config_path,
            lights_path=folder / "lights.toml",
            preset_paths=[presets.shipped_path(), folder / "presets.toml"],
            app_dirs=data_dirs(os.environ),
            reload=self.reload,
            active_app=lambda: self.apps.active_app,
        )
        navigation = NavigationInterface(self._on_nav_key)
        await serve(bus, interface, SettingsInterface(settings, self.router), navigation)
        self.interface = interface
        try:
            await self.apps.load(bus)
            await self.apps.watch(bus)
        except Exception as error:
            log.warning("Cannot follow the focused app: %s", error)
        self.states.watch(bus)

    async def _watch_sleep(self) -> None:
        try:
            bus = await self.system_bus_factory()
        except Exception as error:
            log.warning("Cannot watch for sleep; the TV will not follow the PC to standby: %s", error)
            return
        self._buses.append(bus)
        await SleepWatcher(before=self._before_sleep, after=self._after_resume).run(bus)

    async def _before_sleep(self) -> None:
        self.router.release_all()
        if self.config.sleep.standby_tv_on_suspend:
            self.tv.standby()
            await asyncio.sleep(self.suspend_settle_s)  # let the command leave the adapter

    async def _after_resume(self) -> None:
        self.router.release_all()
        # The adapter's USB link is stale after sleep: start cec-client afresh.
        self._cec_up.clear()
        await self.client.restart()
        try:
            await asyncio.wait_for(self._cec_up.wait(), self.resume_wait_s)
        except TimeoutError:
            log.warning("CEC did not come back within %g s after resume", self.resume_wait_s)
            return
        sleep = self.config.sleep
        self.tv.power_on()
        self.tv.make_active_source()
        if sleep.resume_commands:
            await asyncio.sleep(sleep.resume_delay_s)
            for argv in sleep.resume_commands:
                await self.commands.run(argv, RESUME_COMMAND_TIMEOUT_S)
        self.tv.reclaim(sleep.reclaim_gaps_s)

    async def _watch_config(self) -> None:
        while True:
            await asyncio.sleep(self.mtime_poll_s)
            if self._stat() != self._mtime:
                self.reload()

    def _stat(self) -> float | None:
        try:
            return self.config_path.stat().st_mtime
        except OSError:
            return None

    def _spawn(self, coroutine) -> None:
        task = asyncio.ensure_future(coroutine)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def _shutdown(self, tasks: list[asyncio.Task]) -> None:
        loop = asyncio.get_running_loop()
        for number in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
            loop.remove_signal_handler(number)
        self.router.release_all()
        self.tv.stop()
        for task in [*tasks, *self._background]:
            task.cancel()
        await asyncio.gather(*tasks, *self._background, return_exceptions=True)
        await self.commands.close()
        await self.calls.close()
        await self.states.close()
        for bus in self._buses:
            bus.disconnect()
        log.info("Stopped")
