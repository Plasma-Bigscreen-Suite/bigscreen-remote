import asyncio
import contextlib
import logging
import os
import sys
from pathlib import Path

import pytest

from bigscreen_remote.cec.client import CecClient, client_argv, parse_line
from bigscreen_remote.cec.frames import Frame
from bigscreen_remote.config import CecConfig

FIXTURES = Path(__file__).parents[1] / "fixtures"
FAKE = [sys.executable, str(FIXTURES / "fake_cec_client.py")]


def test_parse_incoming_line():
    assert parse_line("TRAFFIC: [             398]\t>> 01:90:01") == (Frame.parse("01:90:01"), False)


def test_parse_outgoing_line():
    assert parse_line("TRAFFIC: [             312]\t<< 10:8f\n") == (Frame.parse("10:8f"), True)


def test_parse_line_without_the_traffic_prefix():
    assert parse_line(">> 0f:36") == (Frame.parse("0f:36"), False)


@pytest.mark.parametrize(
    "line",
    [
        "",
        "garbage",
        "waiting for input",
        "TRAFFIC: [ 12]\t>> ",
        "TRAFFIC: [ 12]\t>> zz:82",
        "TRAFFIC: [ 12]\t>> 1f:82:1",
        "DEBUG: [ 12]\tsomething",
        "DEBUG:   [ 12]\t>> POLL: TV (0) -> Recorder 1 (1)",
        "TRAFFIC: [ 12]\t?? 1f:82",
        "\x00�",
        "TRAFFIC: [ 12]\t>> " + ":".join(["00"] * 17),
    ],
)
def test_parse_line_ignores(line):
    assert parse_line(line) is None


def test_every_transcript_line_parses_or_is_ignored():
    frames = 0
    for path in (FIXTURES / "cec").glob("*.txt"):
        for line in path.read_text().splitlines():
            frames += parse_line(line) is not None
    assert frames == 119


def test_client_argv():
    config = CecConfig(client="/usr/bin/cec-client", osd_name="PC")
    assert client_argv(config) == ["/usr/bin/cec-client", "-t", "r", "-o", "PC", "-d", "8"]


class Harness:
    def __init__(self, tmp_path, *flags, **options):
        self.log = tmp_path / "stdin.log"
        self.frames: list[tuple[Frame, bool]] = []
        self.states: list[bool] = []
        self.changed = asyncio.Event()
        options.setdefault("backoff", (0.01, 0.02))
        self.client = CecClient(
            [*FAKE, "--log", str(self.log), *flags], on_frame=self._frame, on_state=self._state, **options
        )
        self.task: asyncio.Task | None = None

    def _frame(self, frame, outgoing):
        self.frames.append((frame, outgoing))
        self.changed.set()

    def _state(self, connected):
        self.states.append(connected)
        self.changed.set()

    async def __aenter__(self):
        self.task = asyncio.create_task(self.client.run())
        return self

    async def __aexit__(self, *exc):
        self.task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await self.task

    async def until(self, condition, within=5.0):
        async with asyncio.timeout(within):
            while not condition():
                self.changed.clear()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self.changed.wait(), 0.02)

    def lines(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def starts(self):
        return self.lines().count("START")


async def test_frames_reach_on_frame_with_direction(tmp_path):
    transcript = str(FIXTURES / "cec" / "synthetic-session.txt")
    async with Harness(tmp_path, "--transcript", transcript) as h:
        await h.until(lambda: len(h.frames) == 10)
    assert h.frames[0] == (Frame.parse("10:8f"), True)
    assert h.frames[1] == (Frame.parse("01:90:01"), False)


async def test_send_writes_a_line_to_stdin(tmp_path):
    async with Harness(tmp_path) as h:
        await h.until(lambda: h.client.connected)
        h.client.send("tx 10:44:41")
        await h.until(lambda: h.frames)
    assert h.frames == [(Frame.parse("10:44:41"), True)]
    assert "tx 10:44:41" in h.lines()


async def test_state_goes_true_when_ready_and_false_on_exit(tmp_path):
    async with Harness(tmp_path, "--exit-after", "1") as h:
        await h.until(lambda: h.states == [True])
        assert h.client.connected
        h.client.send("as")
        await h.until(lambda: h.states[:2] == [True, False])


async def test_traffic_also_counts_as_ready(tmp_path):
    transcript = str(FIXTURES / "cec" / "synthetic-session.txt")
    async with Harness(tmp_path, "--no-ready", "--transcript", transcript) as h:
        await h.until(lambda: h.client.connected)
    assert h.states[0] is True


async def test_child_exit_restarts_with_backoff(tmp_path):
    async with Harness(tmp_path, "--refuse-start") as h:
        await h.until(lambda: h.starts() >= 3)
    assert h.states == []
    assert not h.client.connected


async def test_exit_is_logged_with_the_clients_last_words(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        async with Harness(tmp_path, "--refuse-start") as h:
            await h.until(lambda: h.starts() >= 1 and "exited" in caplog.text)
    assert "cec-client exited: unable to open the device on port /dev/ttyACM0" in caplog.text


async def test_raw_power_query_is_answered(tmp_path):
    async with Harness(tmp_path, "--power", "01") as h:
        await h.until(lambda: h.client.connected)
        h.client.send("tx 10:8f")
        await h.until(lambda: len(h.frames) == 2)
    assert h.frames == [(Frame.parse("10:8f"), True), (Frame.parse("01:90:01"), False)]


async def test_backoff_resets_after_a_healthy_run(tmp_path):
    async with Harness(tmp_path, "--exit-after", "1", backoff=(0.01, 30), healthy_s=0.0) as h:
        for wanted in (1, 2, 3):
            await h.until(lambda wanted=wanted: h.starts() == wanted and h.client.connected)
            h.client.send("as")
        await h.until(lambda: h.starts() == 4, within=3)


async def test_backoff_grows_while_runs_are_unhealthy(tmp_path):
    async with Harness(tmp_path, "--refuse-start", backoff=(0.01, 30)) as h:
        await h.until(lambda: h.starts() == 2)
        await asyncio.sleep(0.3)
        assert h.starts() == 2


async def test_silence_sends_a_keepalive_then_kills_and_restarts(tmp_path):
    async with Harness(tmp_path, "--hang", silence_s=0.2) as h:
        await h.until(lambda: h.starts() >= 2)
    assert h.states[:2] == [True, False]


async def test_keepalive_keeps_a_quiet_but_healthy_child(tmp_path):
    async with Harness(tmp_path, silence_s=0.2) as h:
        await h.until(lambda: h.lines().count("pow 0") >= 3)
    assert h.starts() == 1


async def test_send_while_down_is_dropped_and_logged(tmp_path, caplog):
    h = Harness(tmp_path)
    with caplog.at_level(logging.WARNING):
        h.client.send("as")
    assert "CEC is not connected" in caplog.text
    assert "as" in caplog.text


async def test_missing_executable_retries_and_logs_once(tmp_path, caplog):
    client = CecClient(
        [str(tmp_path / "no-such-cec-client")], on_frame=print, on_state=print, backoff=(0.01,)
    )
    with caplog.at_level(logging.WARNING):
        task = asyncio.create_task(client.run())
        await asyncio.sleep(0.2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert caplog.text.count("Cannot start") == 1


async def test_exit_mid_line_does_not_raise(tmp_path):
    async with Harness(tmp_path, "--partial-line") as h:
        await h.until(lambda: h.starts() >= 2)
    assert not h.task.done() or h.task.cancelled()


async def test_non_utf8_output_does_not_raise(tmp_path):
    async with Harness(tmp_path, "--binary") as h:
        await h.until(lambda: h.client.connected)
        h.client.send("tx 10:36")
        await h.until(lambda: h.frames)
    assert h.frames == [(Frame.parse("10:36"), True)]


async def test_overlong_line_does_not_raise(tmp_path):
    transcript = tmp_path / "long.txt"
    transcript.write_text("x" * 200_000 + "\nTRAFFIC: [ 1]\t>> 0f:36\n")
    async with Harness(tmp_path, "--transcript", str(transcript)) as h:
        await h.until(lambda: h.frames)
    assert h.frames == [(Frame.parse("0f:36"), False)]


async def test_cancel_terminates_the_child(tmp_path):
    async with Harness(tmp_path) as h:
        await h.until(lambda: h.client.connected)
        pid = h.client.pid
    assert pid is not None
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert not h.client.connected


async def test_restart_replaces_the_child(tmp_path):
    async with Harness(tmp_path, backoff=(30,)) as h:
        await h.until(lambda: h.client.connected)
        first = h.client.pid
        await h.client.restart()
        await h.until(lambda: h.starts() == 2 and h.client.connected, within=3)
        assert h.client.pid != first
    assert h.states == [True, False, True, False]


async def test_restart_while_not_running_does_nothing(tmp_path):
    await Harness(tmp_path).client.restart()


async def test_on_frame_exception_is_logged_and_reading_continues(tmp_path, caplog):
    async with Harness(tmp_path) as h:
        seen = []

        def boom(frame, outgoing):
            seen.append(frame)
            h.changed.set()
            if len(seen) == 1:
                raise RuntimeError("handler broke")

        h.client.on_frame = boom
        await h.until(lambda: h.client.connected)
        with caplog.at_level(logging.ERROR):
            h.client.send("tx 10:36")
            h.client.send("tx 10:04")
            await h.until(lambda: len(seen) == 2)
    assert "handler broke" in caplog.text


async def test_on_state_exception_is_logged(tmp_path, caplog):
    h = Harness(tmp_path)
    h.client.on_state = lambda connected: (_ for _ in ()).throw(RuntimeError("state broke"))
    with caplog.at_level(logging.ERROR):
        async with h:
            await h.until(lambda: h.client.connected)
    assert "state broke" in caplog.text


async def test_send_to_a_child_that_just_died_is_dropped(tmp_path, caplog):
    async with Harness(tmp_path, backoff=(30,)) as h:
        await h.until(lambda: h.client.connected)
        os.kill(h.client.pid, 9)
        await asyncio.sleep(0.05)
        for _ in range(50):
            h.client.send("tx 10:36")
        await h.until(lambda: not h.client.connected)


async def test_child_that_ignores_terminate_is_killed(tmp_path):
    async with Harness(tmp_path, "--ignore-term", stop_timeout_s=0.1) as h:
        await h.until(lambda: h.client.connected)
        pid = h.client.pid
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


async def test_frames_are_logged_at_debug_level(tmp_path, caplog):
    with caplog.at_level(logging.DEBUG, logger="bigscreen_remote.cec.client"):
        async with Harness(tmp_path, "--power", "01") as h:
            await h.until(lambda: h.client.connected)
            h.client.send("tx 10:8f")
            await h.until(lambda: len(h.frames) == 2)
    assert "CEC << 10:8f" in caplog.text
    assert "CEC >> 01:90:01" in caplog.text
