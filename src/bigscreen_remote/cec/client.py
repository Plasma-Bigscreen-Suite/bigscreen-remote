"""Runs cec-client as a child process and speaks to it in lines of text.

cec-client is started as a recording device with only traffic logging on (`-d 8`). It then
prints one line per CEC frame on the bus:

    TRAFFIC: [             398]	>> 01:90:01        a frame that arrived
    TRAFFIC: [             312]	<< 10:8f           a frame this PC sent

and takes commands on stdin: `on 0`, `standby 0`, `as`, `volup`, `voldown`, `mute`, `pow 0` and
`tx <frame>`. The first nibble of an outgoing frame is this PC's own logical address.

Assumed from libcec's documented behaviour and not yet confirmed on the TV (the capture step of
the hardware verification does that): the exact traffic prefix, and the "waiting for input" line
printed once the adapter is open. The parser only relies on the direction marker and the frame
at the end of the line, and traffic also counts as "ready", so a difference in either is
tolerated."""

import asyncio
import contextlib
import logging
import re
from collections.abc import Callable, Sequence

from ..config import CecConfig
from .frames import Frame, FrameError

log = logging.getLogger(__name__)

READY = "waiting for input"
KEEPALIVE = "pow 0"
_TRAFFIC = re.compile(r"(<<|>>)\s*([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2})*)\s*$")


def parse_line(line: str) -> tuple[Frame, bool] | None:
    """The frame on a traffic line and whether this PC sent it; None for any other line."""
    match = _TRAFFIC.search(line)
    if match is None:
        return None
    try:
        return Frame.parse(match[2]), match[1] == "<<"
    except FrameError:
        return None


def client_argv(config: CecConfig) -> list[str]:
    return [config.client, "-t", "r", "-o", config.osd_name, "-d", "8"]


class CecClient:
    """Keeps one cec-client running: restarts it when it exits or goes silent."""

    def __init__(
        self,
        argv: Sequence[str],
        *,
        on_frame: Callable[[Frame, bool], None],
        on_state: Callable[[bool], None],
        backoff: Sequence[float] = (1, 2, 4, 8, 16, 30),
        silence_s: float = 60.0,
        healthy_s: float = 10.0,
        stop_timeout_s: float = 2.0,
    ) -> None:
        self.argv = list(argv)
        self.on_frame = on_frame
        self.on_state = on_state
        self.backoff = tuple(backoff)
        self.silence_s = silence_s
        self.healthy_s = healthy_s
        self.stop_timeout_s = stop_timeout_s
        self.connected = False
        self._proc: asyncio.subprocess.Process | None = None
        self._restart = asyncio.Event()

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc is not None else None

    def send(self, command: str) -> None:
        if not self.connected:
            log.warning("CEC is not connected; dropped: %s", command)
            return
        self._write(command)

    async def restart(self) -> None:
        """Replace the child now, without waiting out the backoff."""
        if self._proc is None:
            return
        self._restart.set()
        with contextlib.suppress(ProcessLookupError):
            self._proc.terminate()

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        attempt = 0
        warned = False
        while True:
            self._restart.clear()
            started = loop.time()
            was_connected = False
            try:
                self._proc = await asyncio.create_subprocess_exec(
                    *self.argv,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
            except OSError as error:
                if not warned:
                    log.warning("Cannot start %s: %s", self.argv[0], error)
                    warned = True
            else:
                warned = False
                try:
                    await self._session(self._proc)
                finally:
                    was_connected = self.connected
                    await self._stop(self._proc)
            if self._restart.is_set():
                attempt = 0
                continue
            if was_connected and loop.time() - started >= self.healthy_s:
                attempt = 0
            delay = self.backoff[min(attempt, len(self.backoff) - 1)]
            attempt += 1
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._restart.wait(), delay)

    async def _session(self, proc: asyncio.subprocess.Process) -> None:
        pinged = False
        last = ""
        while True:
            try:
                raw = await asyncio.wait_for(proc.stdout.readline(), self.silence_s / 2)
            except TimeoutError:
                if pinged or not self.connected:
                    log.warning("cec-client has gone silent; restarting it")
                    return
                self._write(KEEPALIVE)
                pinged = True
                continue
            except ValueError:  # a line longer than the reader's buffer; not traffic
                continue
            if not raw:
                log.warning("cec-client exited: %s", last or "it printed nothing")
                return
            pinged = False
            line = raw.decode(errors="replace")
            parsed = parse_line(line)
            if parsed is None and line.strip():
                last = line.strip()[:200]
            if not self.connected and (parsed is not None or READY in line):
                self._set_connected(True)
            if parsed is not None:
                log.debug("CEC %s %s", "<<" if parsed[1] else ">>", parsed[0].encode())
                try:
                    self.on_frame(*parsed)
                except Exception:
                    log.exception("Handling CEC frame %s failed", parsed[0].encode())

    async def _stop(self, proc: asyncio.subprocess.Process) -> None:
        self._set_connected(False)
        with contextlib.suppress(ProcessLookupError):
            proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), self.stop_timeout_s)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()

    def _write(self, command: str) -> None:
        self._proc.stdin.write(f"{command}\n".encode())

    def _set_connected(self, connected: bool) -> None:
        if connected == self.connected:
            return
        self.connected = connected
        try:
            self.on_state(connected)
        except Exception:
            log.exception("Handling the CEC connection change failed")
