import asyncio
import contextlib
import errno
import logging
import sys

import pytest

from bigscreen_remote.adapters.evdev_io import CLONE_SUFFIX, EvdevIO
from bigscreen_remote.config import DeviceConfig
from bigscreen_remote.ports import InputEvent
from tests.fake_evdev import EV_KEY, EV_REL, EV_SYN, FakeEvdev, UInputError


class Harness:
    def __init__(self, evdev=None, **options):
        self.evdev = evdev or FakeEvdev()
        self.events: list[InputEvent] = []
        self.lost = 0
        options.setdefault("rescan_s", 0.01)
        self.io = EvdevIO(
            DeviceConfig(), on_event=self.events.append, on_lost=self._lost, evdev=self.evdev, **options
        )

    def _lost(self):
        self.lost += 1

    async def __aenter__(self):
        self.task = asyncio.create_task(self.io.run())
        await asyncio.sleep(0.03)
        return self

    async def __aexit__(self, *exc):
        self.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.task

    async def settle(self):
        await asyncio.sleep(0.05)


def remote(evdev):
    kbd = evdev.add("/dev/input/event3", "XING WEI 2.4G USB USB Composite Device")
    mouse = evdev.add("/dev/input/event4", "XING WEI Mouse", capabilities={EV_KEY: [0x110], EV_REL: [0, 1]})
    return kbd, mouse


async def test_only_matching_vendor_and_product_are_grabbed():
    evdev = FakeEvdev()
    kbd, mouse = remote(evdev)
    other = evdev.add("/dev/input/event9", "Some keyboard", vendor=0x046D, product=0xC31C)
    async with Harness(evdev) as h:
        assert kbd.grabbed and mouse.grabbed and not other.grabbed
        assert h.io.devices == ("/dev/input/event3", "/dev/input/event4")
        assert other.closed


async def test_nodes_without_key_or_rel_events_are_skipped():
    evdev = FakeEvdev()
    bare = evdev.add("/dev/input/event8", "XING WEI", capabilities={EV_SYN: [0]})
    async with Harness(evdev) as h:
        assert not bare.grabbed
        assert h.io.devices == ()


async def test_own_clones_are_never_grabbed():
    evdev = FakeEvdev()
    clone = evdev.add("/dev/input/event20", "XING WEI" + CLONE_SUFFIX)
    async with Harness(evdev):
        assert not clone.grabbed


async def test_one_clone_per_grabbed_node_and_one_action_keyboard():
    evdev = FakeEvdev()
    kbd, mouse = remote(evdev)
    async with Harness(evdev):
        assert evdev.clone_of(kbd.path).name == kbd.name + CLONE_SUFFIX
        assert evdev.clone_of(mouse.path).name == mouse.name + CLONE_SUFFIX
        assert len(evdev.uinputs) == 3
        assert 28 in evdev.keyboard.events[EV_KEY]
        assert 0x110 not in evdev.keyboard.events[EV_KEY]


async def test_events_are_delivered_with_the_device_path():
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    async with Harness(evdev) as h:
        kbd.feed(EV_KEY, 28, 1)
        await h.settle()
        assert h.events == [InputEvent("/dev/input/event3", EV_KEY, 28, 1)]


async def test_write_goes_to_the_clone_of_the_source_device():
    evdev = FakeEvdev()
    kbd, mouse = remote(evdev)
    async with Harness(evdev) as h:
        h.io.write(InputEvent(mouse.path, EV_REL, 0, 5))
        assert evdev.clone_of(mouse.path).written == [(EV_REL, 0, 5)]
        assert evdev.clone_of(kbd.path).written == []


async def test_write_for_unknown_device_is_dropped():
    async with Harness() as h:
        h.io.write(InputEvent("/dev/input/event99", EV_KEY, 28, 1))


async def test_press_and_release_use_the_action_keyboard_and_sync():
    async with Harness() as h:
        h.io.press(28)
        h.io.release(28)
        assert h.evdev.keyboard.written == [(EV_KEY, 28, 1), (EV_SYN, 0, 0), (EV_KEY, 28, 0), (EV_SYN, 0, 0)]


async def test_no_uinput_access_is_logged_once_and_presses_are_dropped(caplog):
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    evdev.uinput_error = PermissionError(errno.EACCES, "Permission denied")
    with caplog.at_level(logging.ERROR):
        async with Harness(evdev) as h:
            h.io.press(28)
            assert not kbd.grabbed
            assert h.io.devices == ()
            evdev.uinput_error = None
            await h.settle()
            assert kbd.grabbed
            h.io.press(28)
            assert evdev.keyboard.written[0] == (EV_KEY, 28, 1)
    assert caplog.text.count("Cannot create virtual input devices") == 1


async def test_uinput_refused_by_python_evdev_is_logged_once_and_retried(caplog):
    # python-evdev checks /dev/uinput before opening it and raises its own UInputError.
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    evdev.uinput_error = UInputError('"/dev/uinput" cannot be opened for writing')
    with caplog.at_level(logging.ERROR):
        async with Harness(evdev) as h:
            await h.settle()
            assert not h.task.done()
            assert not kbd.grabbed
            evdev.uinput_error = None
            await h.settle()
            assert kbd.grabbed
    assert caplog.text.count("Cannot create virtual input devices") == 1


async def test_clone_refused_by_python_evdev_releases_the_grab_and_retries(caplog):
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    harness = Harness(evdev)
    harness.io._ensure_keyboard()
    evdev.uinput_error = UInputError("uinput device name must not be longer than 80 characters")
    with caplog.at_level(logging.WARNING):
        async with harness as h:
            assert not h.task.done()
            assert not kbd.grabbed and kbd.closed
            evdev.uinput_error = None
            await h.settle()
            assert kbd.grabbed
    assert "80 characters" in caplog.text


async def test_grab_failure_is_logged_once_and_retried(caplog):
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    kbd.grab_errors = [OSError(errno.EBUSY, "Device or resource busy")] * 3
    with caplog.at_level(logging.WARNING):
        async with Harness(evdev) as h:
            await h.settle()
            assert kbd.grabbed
    assert caplog.text.count("Cannot grab /dev/input/event3") == 1
    assert "another program" in caplog.text


async def test_unplug_calls_on_lost_closes_clones_and_rescans():
    evdev = FakeEvdev()
    kbd, mouse = remote(evdev)
    async with Harness(evdev) as h:
        first = evdev.clone_of(kbd.path)
        kbd.unplug()
        del evdev.nodes[kbd.path]
        await h.settle()
        assert h.lost == 1
        assert first.closed and kbd.closed
        assert h.io.devices == (mouse.path,)
        again = evdev.add(kbd.path, kbd.name)
        await h.settle()
        assert again.grabbed
        assert h.io.devices == (kbd.path, mouse.path)


async def test_clone_is_still_writable_while_on_lost_runs():
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    harness = Harness(evdev)
    harness._lost = lambda: harness.io.write(InputEvent(kbd.path, EV_KEY, 28, 0))
    harness.io.on_lost = harness._lost
    async with harness as h:
        clone = evdev.clone_of(kbd.path)
        kbd.unplug()
        await h.settle()
        assert clone.written == [(EV_KEY, 28, 0)]


async def test_no_device_at_start_keeps_scanning():
    evdev = FakeEvdev()
    async with Harness(evdev) as h:
        assert h.io.devices == ()
        kbd, _ = remote(evdev)
        await h.settle()
        assert kbd.grabbed


async def test_device_opening_error_is_skipped():
    evdev = FakeEvdev()
    kbd, mouse = remote(evdev)
    evdev.open_errors[kbd.path] = PermissionError(errno.EACCES, "Permission denied")
    async with Harness(evdev) as h:
        assert h.io.devices == (mouse.path,)


async def test_close_ungrabs_and_closes_everything():
    evdev = FakeEvdev()
    kbd, mouse = remote(evdev)
    async with Harness(evdev) as h:
        clones = list(evdev.uinputs)
    assert not kbd.grabbed and not mouse.grabbed
    assert kbd.closed and mouse.closed
    assert all(clone.closed for clone in clones)
    assert h.io.devices == ()


async def test_close_survives_a_device_that_is_already_gone():
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    kbd.ungrab_error = OSError(errno.ENODEV, "No such device")
    async with Harness(evdev):
        pass
    assert kbd.closed


async def test_set_device_regrabs_with_the_new_ids():
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    other = evdev.add("/dev/input/event9", "Other remote", vendor=0x1234, product=0x5678)
    async with Harness(evdev) as h:
        h.io.set_device(DeviceConfig(vendor=0x1234, product=0x5678))
        await h.settle()
        assert not kbd.grabbed and other.grabbed
        assert h.io.devices == (other.path,)
        assert h.lost == 0


async def test_on_event_exception_is_logged_and_reading_continues(caplog):
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    harness = Harness(evdev)
    seen = []

    def boom(event):
        seen.append(event)
        if len(seen) == 1:
            raise RuntimeError("router broke")

    harness.io.on_event = boom
    with caplog.at_level(logging.ERROR):
        async with harness as h:
            kbd.feed(EV_KEY, 28, 1)
            kbd.feed(EV_KEY, 28, 0)
            await h.settle()
    assert len(seen) == 2
    assert "router broke" in caplog.text


async def test_listen_only_mode_neither_grabs_nor_clones():
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    async with Harness(evdev, grab=False) as h:
        kbd.feed(EV_KEY, 28, 1)
        await h.settle()
        assert not kbd.grabbed
        assert evdev.uinputs == []
        assert h.events == [InputEvent(kbd.path, EV_KEY, 28, 1)]
        assert h.io.names[kbd.path] == kbd.name
        h.io.press(28)


def test_real_module_is_imported_lazily(monkeypatch):
    fake = FakeEvdev()
    monkeypatch.setitem(sys.modules, "evdev", fake)
    io = EvdevIO(DeviceConfig(), on_event=print, on_lost=print)
    assert io.evdev is fake


def test_missing_module_gives_a_clear_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "evdev", None)
    with pytest.raises(RuntimeError, match="python-evdev is not installed"):
        EvdevIO(DeviceConfig(), on_event=print, on_lost=print)


async def test_clone_creation_failure_releases_the_grab_and_retries(caplog):
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    harness = Harness(evdev)
    harness.io._ensure_keyboard()
    evdev.uinput_error = OSError(errno.ENOSPC, "No space left on device")
    with caplog.at_level(logging.WARNING):
        async with harness as h:
            assert not kbd.grabbed
            evdev.uinput_error = None
            await h.settle()
            assert kbd.grabbed


async def test_on_lost_exception_is_logged(caplog):
    evdev = FakeEvdev()
    kbd, _ = remote(evdev)
    harness = Harness(evdev)
    harness.io.on_lost = lambda: (_ for _ in ()).throw(RuntimeError("release broke"))
    with caplog.at_level(logging.ERROR):
        async with harness as h:
            kbd.unplug()
            await h.settle()
            assert kbd.closed
    assert "release broke" in caplog.text
