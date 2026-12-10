"""The remote's input devices and the virtual devices its keys are sent back out on.

This is the only module that imports python-evdev, and only when it is asked to, so the rest of
the daemon imports and runs where evdev does not exist."""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from .. import keycodes
from ..config import DeviceConfig
from ..ports import InputEvent

log = logging.getLogger(__name__)

CLONE_SUFFIX = " (bigscreen-remote)"
KEYBOARD_NAME = "bigscreen-remote keys"


@dataclass
class _Node:
    device: Any
    clone: Any
    task: asyncio.Task


class EvdevIO:
    """Grabs every input node of the remote and gives each a virtual twin to forward to.

    With `grab=False` it only listens: nothing is grabbed and nothing virtual is created."""

    def __init__(
        self,
        device: DeviceConfig,
        *,
        on_event: Callable[[InputEvent], None],
        on_lost: Callable[[], None],
        rescan_s: float = 2.0,
        grab: bool = True,
        evdev: ModuleType | None = None,
    ) -> None:
        if evdev is None:
            try:
                import evdev
            except ImportError:
                raise RuntimeError("python-evdev is not installed (it only exists on Linux)") from None
        self.evdev = evdev
        self.device = device
        self.on_event = on_event
        self.on_lost = on_lost
        self.rescan_s = rescan_s
        self.grab = grab
        self.names: dict[str, str] = {}
        self._nodes: dict[str, _Node] = {}
        self._keyboard: Any = None
        self._warned: set[str] = set()

    @property
    def devices(self) -> tuple[str, ...]:
        return tuple(sorted(self._nodes))

    async def run(self) -> None:
        try:
            while True:
                self._scan()
                await asyncio.sleep(self.rescan_s)
        finally:
            self.close()

    def close(self) -> None:
        for path in list(self._nodes):
            self._drop(path)
        if self._keyboard is not None:
            self._keyboard.close()
            self._keyboard = None

    def set_device(self, device: DeviceConfig) -> None:
        """Follow a different remote from the next scan on."""
        self.device = device
        for path in list(self._nodes):
            self._drop(path)

    # KeySink

    def write(self, event: InputEvent) -> None:
        node = self._nodes.get(event.device)
        if node is not None and node.clone is not None:
            node.clone.write(event.type, event.code, event.value)

    def press(self, code: int) -> None:
        self._key(code, 1)

    def release(self, code: int) -> None:
        self._key(code, 0)

    def _key(self, code: int, value: int) -> None:
        if self._keyboard is None:
            log.debug("No virtual keyboard; dropped %s", keycodes.name(code))
            return
        self._keyboard.write(keycodes.EV_KEY, code, value)
        self._keyboard.syn()

    # Devices

    def _ensure_keyboard(self) -> bool:
        if self._keyboard is not None:
            return True
        keys = sorted({code for name, code in keycodes.CODES.items() if name.startswith("KEY_")})
        try:
            self._keyboard = self.evdev.UInput(events={keycodes.EV_KEY: keys}, name=KEYBOARD_NAME)
        except (OSError, self.evdev.UInputError) as error:
            if "uinput" not in self._warned:
                self._warned.add("uinput")
                log.error("Cannot create virtual input devices (is /dev/uinput writable?): %s", error)
            return False
        self._warned.discard("uinput")
        return True

    def _scan(self) -> None:
        if self.grab and not self._ensure_keyboard():
            return
        for path in self.evdev.list_devices():
            if path in self._nodes:
                continue
            try:
                device = self.evdev.InputDevice(path)
            except OSError:
                continue
            if not self._wanted(device):
                device.close()
                continue
            clone = None
            if self.grab:
                try:
                    device.grab()
                    clone = self.evdev.UInput.from_device(device, name=device.name + CLONE_SUFFIX)
                except (OSError, self.evdev.UInputError) as error:
                    if path not in self._warned:
                        self._warned.add(path)
                        log.warning(
                            "Cannot grab %s (%s): %s. If another program holds it, stop that program; "
                            "trying again every %g s",
                            path,
                            device.name,
                            error,
                            self.rescan_s,
                        )
                    self._let_go(device)
                    continue
                self._warned.discard(path)
            log.info("Using %s (%s)", path, device.name)
            self.names[path] = device.name
            self._nodes[path] = _Node(device, clone, asyncio.ensure_future(self._read(path, device)))

    def _wanted(self, device: Any) -> bool:
        if (device.info.vendor, device.info.product) != (self.device.vendor, self.device.product):
            return False
        if device.name.endswith(CLONE_SUFFIX):
            return False
        capabilities = device.capabilities()
        return keycodes.EV_KEY in capabilities or keycodes.EV_REL in capabilities

    async def _read(self, path: str, device: Any) -> None:
        try:
            async for event in device.async_read_loop():
                try:
                    self.on_event(InputEvent(path, event.type, event.code, event.value))
                except Exception:
                    log.exception("Handling an event from %s failed", path)
        except OSError as error:
            log.warning("Lost %s: %s", path, error)
            # The twin is still there while held keys are released, then it goes too.
            try:
                self.on_lost()
            except Exception:
                log.exception("Releasing keys after losing %s failed", path)
            self._drop(path)

    def _drop(self, path: str) -> None:
        node = self._nodes.pop(path)
        if node.task is not asyncio.current_task():
            node.task.cancel()
        self._let_go(node.device)
        if node.clone is not None:
            node.clone.close()

    @staticmethod
    def _let_go(device: Any) -> None:
        with contextlib.suppress(OSError):
            device.ungrab()
        with contextlib.suppress(OSError):
            device.close()
