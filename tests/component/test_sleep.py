import asyncio
import contextlib
import logging
import os

import pytest

from bigscreen_remote.adapters.sleep import SleepWatcher
from tests.fake_dbus import FakeMessageBus, error, reply, signal

MANAGER = "org.freedesktop.login1.Manager"


class Harness:
    def __init__(self, before=None, after=None, **options):
        self.bus = FakeMessageBus()
        self.fds: list[int] = []
        self.bus.replies["Inhibit"] = self._inhibit
        self.log: list[str] = []
        self.watcher = SleepWatcher(before=before or self._before, after=after or self._after, **options)

    def _inhibit(self, message):
        read_end, write_end = os.pipe()
        os.close(write_end)
        self.fds.append(read_end)
        return reply(0, unix_fds=[read_end])

    async def _before(self):
        self.log.append("before")

    async def _after(self):
        self.log.append("after")

    async def __aenter__(self):
        self.task = asyncio.create_task(self.watcher.run(self.bus))
        await asyncio.sleep(0.01)
        return self

    async def __aexit__(self, *exc):
        self.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.task

    async def sleep_signal(self, going):
        self.bus.emit(signal(MANAGER, "PrepareForSleep", going, path="/org/freedesktop/login1"))
        await asyncio.sleep(0.02)

    @staticmethod
    def is_open(fd):
        try:
            os.fstat(fd)
        except OSError:
            return False
        return True


async def test_takes_a_delay_inhibitor_at_start():
    async with Harness() as h:
        assert h.bus.calls[0][0] == "AddMatch"
        assert h.bus.calls[1] == (
            "Inhibit",
            ("sleep", "bigscreen-remote", "Turn the TV off before the PC sleeps", "delay"),
        )
        assert h.is_open(h.fds[0])
    assert not h.is_open(h.fds[0])


async def test_before_runs_then_inhibitor_is_released():
    async with Harness() as h:
        await h.sleep_signal(True)
        assert h.log == ["before"]
        assert not h.is_open(h.fds[0])


async def test_slow_before_is_cut_off():
    async def slow():
        await asyncio.sleep(30)

    async with Harness(before=slow, before_timeout_s=0.05) as h:
        await h.sleep_signal(True)
        await asyncio.sleep(0.1)
        assert not h.is_open(h.fds[0])


def test_before_timeout_defaults_to_four_seconds():
    assert Harness().watcher.before_timeout_s == 4.0


async def test_after_runs_on_resume_and_inhibitor_is_retaken():
    async with Harness() as h:
        await h.sleep_signal(True)
        await h.sleep_signal(False)
        assert h.log == ["before", "after"]
        assert len(h.fds) == 2
        assert h.is_open(h.fds[1])


async def test_before_exception_still_releases_the_inhibitor(caplog):
    async def broken():
        raise RuntimeError("standby failed")

    with caplog.at_level(logging.ERROR):
        async with Harness(before=broken) as h:
            await h.sleep_signal(True)
            assert not h.is_open(h.fds[0])
    assert "standby failed" in caplog.text


async def test_after_exception_is_logged_and_watching_continues(caplog):
    async def broken():
        raise RuntimeError("resume failed")

    with caplog.at_level(logging.ERROR):
        async with Harness(after=broken) as h:
            await h.sleep_signal(False)
            await h.sleep_signal(True)
            assert h.log == ["before"]
    assert "resume failed" in caplog.text


async def test_logind_unavailable_is_logged_and_run_returns(caplog):
    harness = Harness()
    harness.bus.replies["AddMatch"] = OSError("no system bus")
    with caplog.at_level(logging.WARNING):
        await harness.watcher.run(harness.bus)
    assert "Cannot watch for sleep" in caplog.text


async def test_refused_inhibitor_is_logged_but_sleep_is_still_handled(caplog):
    harness = Harness()
    harness.bus.replies["Inhibit"] = error("org.freedesktop.DBus.Error.AccessDenied")
    with caplog.at_level(logging.WARNING):
        async with harness as h:
            await h.sleep_signal(True)
            assert h.log == ["before"]
    assert "No sleep delay" in caplog.text


async def test_unrelated_signals_are_ignored():
    async with Harness() as h:
        h.bus.emit(signal(MANAGER, "PrepareForShutdown", True, path="/org/freedesktop/login1"))
        h.bus.emit(signal("org.example", "PrepareForSleep", True))
        h.bus.emit(reply())
        await asyncio.sleep(0.02)
        assert h.log == []


async def test_cancel_inside_before_propagates():
    started = asyncio.Event()

    async def slow():
        started.set()
        await asyncio.sleep(30)

    harness = Harness(before=slow)
    task = asyncio.create_task(harness.watcher.run(harness.bus))
    await asyncio.sleep(0.01)
    harness.bus.emit(signal(MANAGER, "PrepareForSleep", True, path="/org/freedesktop/login1"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not harness.is_open(harness.fds[0])


async def test_resume_retakes_inhibitor_before_slow_recovery():
    started = asyncio.Event()

    async def slow():
        started.set()
        await asyncio.Event().wait()

    async with Harness(after=slow) as h:
        await h.sleep_signal(True)
        await h.sleep_signal(False)
        await asyncio.wait_for(started.wait(), 1)
        assert len(h.fds) == 2
        assert h.is_open(h.fds[1])
    assert not h.is_open(h.fds[-1])


async def test_second_suspend_cancels_resume_and_prepares_without_waiting():
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def slow():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    async with Harness(after=slow) as h:
        await h.sleep_signal(True)
        await h.sleep_signal(False)
        await asyncio.wait_for(started.wait(), 1)
        await h.sleep_signal(True)
        assert h.log == ["before", "before"]
        assert cancelled.is_set()
        assert not h.is_open(h.fds[-1])
        await h.sleep_signal(False)
        assert len(h.fds) == 3
        assert h.is_open(h.fds[-1])


async def test_shutdown_while_stale_recovery_is_cleaned_up_stops_the_watcher():
    # Cancelling recovery can take time, as when a resume command is killed and waited for.
    started = asyncio.Event()
    cleaning = asyncio.Event()

    async def slow():
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cleaning.set()
            await asyncio.sleep(0.1)
            raise

    harness = Harness(after=slow)
    task = asyncio.create_task(harness.watcher.run(harness.bus))
    await asyncio.sleep(0.01)
    await harness.sleep_signal(True)
    await harness.sleep_signal(False)
    await asyncio.wait_for(started.wait(), 1)
    harness.bus.emit(signal(MANAGER, "PrepareForSleep", True, path="/org/freedesktop/login1"))
    await asyncio.wait_for(cleaning.wait(), 1)
    task.cancel()
    done, _ = await asyncio.wait({task}, timeout=1)
    if not done:
        task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    assert done, "the watcher kept running after it was cancelled"
    assert not harness.is_open(harness.fds[-1])
