"""A stand-in for the python-evdev module, for machines without it or without /dev/uinput."""

import asyncio
import errno
from types import SimpleNamespace

EV_SYN, EV_KEY, EV_REL = 0, 1, 2


class UInputError(Exception):
    """Like python-evdev's: raised, not an OSError, when /dev/uinput is missing or not
    writable, or when a virtual device's name is too long."""


class FakeInputDevice:
    def __init__(self, path, name, vendor=0x1915, product=0x1025, capabilities=None):
        self.path = path
        self.name = name
        self.info = SimpleNamespace(vendor=vendor, product=product)
        self._capabilities = {EV_KEY: [28, 103]} if capabilities is None else capabilities
        self.queue: asyncio.Queue = asyncio.Queue()
        self.grab_errors: list[Exception] = []
        self.grabbed = False
        self.closed = False
        self.ungrab_error: Exception | None = None

    def capabilities(self):
        return self._capabilities

    def grab(self):
        if self.grab_errors:
            raise self.grab_errors.pop(0)
        self.grabbed = True

    def ungrab(self):
        if self.ungrab_error is not None:
            raise self.ungrab_error
        self.grabbed = False

    def close(self):
        self.closed = True

    async def async_read_loop(self):
        while True:
            item = await self.queue.get()
            if isinstance(item, Exception):
                raise item
            yield item

    def feed(self, type_, code, value):
        self.queue.put_nowait(SimpleNamespace(type=type_, code=code, value=value))

    def unplug(self):
        self.queue.put_nowait(OSError(errno.ENODEV, "No such device"))


class FakeEvdev:
    def __init__(self):
        self.ecodes = SimpleNamespace(EV_SYN=EV_SYN, EV_KEY=EV_KEY, EV_REL=EV_REL)
        self.UInputError = UInputError
        self.nodes: dict[str, FakeInputDevice] = {}
        self.open_errors: dict[str, Exception] = {}
        self.uinputs: list = []
        self.uinput_error: Exception | None = None
        self.opened: list[str] = []
        module = self

        class UInput:
            def __init__(self, events=None, name="py-evdev-uinput", source=None):
                if module.uinput_error is not None:
                    raise module.uinput_error
                self.events = events
                self.name = name
                self.source = source
                self.written: list[tuple[int, int, int]] = []
                self.closed = False
                self.write_error: Exception | None = None
                module.uinputs.append(self)

            @classmethod
            def from_device(cls, device, name="py-evdev-uinput"):
                return cls(name=name, source=device)

            def write(self, type_, code, value):
                if self.write_error is not None:
                    raise self.write_error
                self.written.append((type_, code, value))

            def syn(self):
                self.written.append((EV_SYN, 0, 0))

            def close(self):
                self.closed = True

        self.UInput = UInput

    def add(self, path, name, **kwargs):
        self.nodes[path] = FakeInputDevice(path, name, **kwargs)
        return self.nodes[path]

    def list_devices(self):
        return list(self.nodes)

    def InputDevice(self, path):
        self.opened.append(path)
        if path in self.open_errors:
            raise self.open_errors[path]
        return self.nodes[path]

    def clone_of(self, path):
        return next(u for u in self.uinputs if u.source is self.nodes[path] and not u.closed)

    @property
    def keyboard(self):
        return next(u for u in self.uinputs if u.source is None and not u.closed)
