"""What the daemon knows about the TV, learned from the CEC bus, and what it does to it.

Power comes from the TV's answers to a regular query and goes back to unknown when the answers
stop. The active source comes from the bus's own announcements and is kept until a newer one
arrives. Anything unknown is treated as "leave the remote alone"."""

import logging
from collections.abc import Callable, Sequence
from enum import Enum

from ..config import CecConfig, WakeConfig
from ..ports import CecBus, Clock, Handle, VolumeStep
from .frames import AUDIO, BROADCAST, TV, Frame, Opcode, UserControl

log = logging.getLogger(__name__)

STALE_POLLS = 3
WAKE_POLL_S = 1.0
MIN_GAP_S = 1.0  # between input claims, and between power queries, caused by key presses
NAV_RELEASE_S = 0.5

_VOLUME_CODE = {
    VolumeStep.UP: UserControl.VOLUME_UP,
    VolumeStep.DOWN: UserControl.VOLUME_DOWN,
    VolumeStep.MUTE: UserControl.MUTE,
}
_VOLUME_NAMED = {VolumeStep.UP: "volup", VolumeStep.DOWN: "voldown", VolumeStep.MUTE: "mute"}


class Power(Enum):
    ON = "on"
    STANDBY = "standby"
    UNKNOWN = "unknown"


class Source(Enum):
    SELF = "self"
    OTHER = "other"
    UNKNOWN = "unknown"


class Tv:
    def __init__(
        self,
        bus: CecBus,
        *,
        cec: CecConfig,
        wake: WakeConfig,
        clock: Clock,
        on_nav_key: Callable[[int, bool], None],
        on_change: Callable[[], None],
    ) -> None:
        self.bus = bus
        self.cec = cec
        self.wake = wake
        self.clock = clock
        self.on_nav_key = on_nav_key
        self.on_change = on_change
        self._power = Power.UNKNOWN
        self._power_at = 0.0
        self._source = Source.UNKNOWN
        self._address: int | None = None  # this PC's logical address
        self._physical: bytes | None = None  # and its physical address
        self._audio_fallback = False
        self._waking = False
        self._last_claim = float("-inf")
        self._last_query = float("-inf")
        self._nav_key: int | None = None
        self._poll_timer: Handle | None = None
        self._nav_timer: Handle | None = None
        self._wake_timers: list[Handle] = []
        self._claim_timers: list[Handle] = []
        self._reclaim_timers: list[Handle] = []
        self._reported = self._snapshot()

    # State

    @property
    def power(self) -> Power:
        if self.clock.now() - self._power_at > STALE_POLLS * self.cec.poll_s:
            return Power.UNKNOWN
        return self._power

    @property
    def source(self) -> Source:
        return self._source

    @property
    def connected(self) -> bool:
        return self.bus.connected

    @property
    def waking(self) -> bool:
        return self._waking

    # Life cycle

    def start(self) -> None:
        self._poll()

    def stop(self) -> None:
        self._cancel(self._poll_timer)
        self._poll_timer = None
        self._end_wake()
        self._cancel_all(self._claim_timers)
        self._cancel_all(self._reclaim_timers)
        self._release_nav()

    def set_config(self, cec: CecConfig, wake: WakeConfig) -> None:
        self.cec = cec
        self.wake = wake
        self._audio_fallback = False
        self._cancel(self._poll_timer)
        self._poll_timer = self.clock.call_later(cec.poll_s, self._poll)

    def on_bus_state(self, connected: bool) -> None:
        if connected:
            self._poll()
            return
        self._power, self._source = Power.UNKNOWN, Source.UNKNOWN
        self._address = self._physical = None
        self._end_wake()
        self._cancel_all(self._claim_timers)
        self._cancel_all(self._reclaim_timers)
        self._release_nav()
        self._notify()

    # The bus

    def on_frame(self, frame: Frame, outgoing: bool) -> None:
        if outgoing:
            self._sent(frame)
        else:
            self._received(frame)
        if self._waking and self.power is Power.ON and self._source is Source.SELF:
            self._end_wake()
        self._notify()

    def _sent(self, frame: Frame) -> None:
        # A frame with no opcode is cec-client probing for a free address, which may be refused.
        if frame.opcode is None or frame.initiator == BROADCAST:
            return
        self._address = frame.initiator
        if frame.opcode == Opcode.STANDBY and frame.destination in (TV, BROADCAST):
            # Sent from here (the PC going to sleep, or a D-Bus caller): no need to wait for a poll.
            self._power = Power.STANDBY
            self._power_at = self.clock.now()
        if len(frame.params) < 2:
            return
        if frame.opcode == Opcode.REPORT_PHYSICAL_ADDRESS:
            self._physical = frame.params[:2]
        elif frame.opcode == Opcode.ACTIVE_SOURCE:
            self._physical = frame.params[:2]
            self._source = Source.SELF

    def _received(self, frame: Frame) -> None:
        opcode, params = frame.opcode, frame.params
        if opcode == Opcode.REPORT_POWER_STATUS:
            if frame.initiator == TV and params and params[0] <= 3:
                # 0 is on. 2 (turning on) is not usable yet, so it counts as standby, like 1 and 3.
                self._power = Power.ON if params[0] == 0 else Power.STANDBY
                self._power_at = self.clock.now()
        elif opcode == Opcode.STANDBY:
            if frame.initiator == TV:
                self._power = Power.STANDBY
                self._power_at = self.clock.now()
        elif opcode == Opcode.ACTIVE_SOURCE:
            if len(params) >= 2:
                self._source = Source.SELF if self._is_me(frame.initiator, params[:2]) else Source.OTHER
        elif opcode == Opcode.ROUTING_CHANGE:
            if len(params) >= 4:
                self._routed_to(params[2:4])
        elif opcode == Opcode.SET_STREAM_PATH:
            if len(params) >= 2:
                self._routed_to(params[:2])
        elif opcode == Opcode.FEATURE_ABORT:
            refused = bool(params) and params[0] == Opcode.USER_CONTROL_PRESSED
            if frame.initiator == TV and refused and not self._audio_fallback:
                self._audio_fallback = True
                if self.cec.volume_target == "auto":
                    log.info("The TV refuses volume commands; sending them to the audio system instead")
        elif opcode == Opcode.USER_CONTROL_PRESSED:
            if self._to_me(frame) and params:
                self._nav_pressed(params[0])
        elif opcode == Opcode.USER_CONTROL_RELEASED and self._to_me(frame):
            self._release_nav()

    def _is_me(self, initiator: int, physical: bytes) -> bool:
        return initiator == self._address or physical == self._physical

    def _routed_to(self, physical: bytes) -> None:
        if self._physical is None:
            self._source = Source.UNKNOWN
        else:
            self._source = Source.SELF if physical == self._physical else Source.OTHER

    def _to_me(self, frame: Frame) -> bool:
        if frame.broadcast:
            return False
        return self._address is None or frame.destination == self._address

    # Key presses

    def gate(self) -> bool:
        if not self.wake.enabled or not self.bus.connected:
            return False
        if self._waking:
            return True
        power, now = self.power, self.clock.now()
        if power is Power.STANDBY:
            self._start_wake()
            return True
        if power is Power.UNKNOWN:
            if now - self._last_query >= MIN_GAP_S:
                self._last_query = now
                self._query_power()
            return False
        if self._source is Source.OTHER:
            if now - self._last_claim >= MIN_GAP_S:
                self.make_active_source()
            return True
        return False

    def _start_wake(self) -> None:
        log.info("TV is in standby: turning it on")
        self._waking = True
        self.power_on()
        self.make_active_source()
        self._cancel_all(self._claim_timers)
        self._claim_timers = [
            self.clock.call_later(delay, self.make_active_source) for delay in self.wake.reassert_s
        ]
        self._wake_timers = [self.clock.call_later(self.wake.timeout_s, self._wake_timed_out)]
        self._wake_poll()

    def _wake_poll(self) -> None:
        self._wake_timers.append(self.clock.call_later(WAKE_POLL_S, self._wake_tick))

    def _wake_tick(self) -> None:
        self._query_power()
        self._wake_poll()

    def _wake_timed_out(self) -> None:
        log.warning("TV did not report being on within %g s", self.wake.timeout_s)
        self._end_wake()

    def _end_wake(self) -> None:
        self._waking = False
        self._cancel_all(self._wake_timers)

    # Commands

    def power_on(self) -> None:
        self.bus.send("on 0")

    def standby(self) -> None:
        self.bus.send("standby 0")

    def make_active_source(self) -> None:
        self._last_claim = self.clock.now()
        self.bus.send("as")

    def send(self, command: str) -> None:
        self.bus.send(command)

    def reclaim(self, gaps_s: Sequence[float]) -> None:
        """Claim the TV's input again after each gap, one after the other."""
        self._cancel_all(self._reclaim_timers)
        moment = 0.0
        for gap in gaps_s:
            moment += gap
            self._reclaim_timers.append(self.clock.call_later(moment, self.make_active_source))

    def volume(self, step: VolumeStep) -> None:
        if not self.bus.connected:
            log.warning("Volume %s dropped: CEC is not connected", step.value)
            return
        if self._address is None:
            self.bus.send(_VOLUME_NAMED[step])
            return
        target = self.cec.volume_target
        to_audio = target == "audio" or (target == "auto" and self._audio_fallback)
        route = f"{self._address:x}{AUDIO if to_audio else TV:x}"
        self.bus.send(f"tx {route}:{Opcode.USER_CONTROL_PRESSED:02x}:{_VOLUME_CODE[step]:02x}")
        self.bus.send(f"tx {route}:{Opcode.USER_CONTROL_RELEASED:02x}")

    # The TV's own remote

    def _nav_pressed(self, control: int) -> None:
        key = self.cec.navigation.get(control) if self.cec.navigation_enabled else None
        if key is None:
            return
        if key != self._nav_key:
            self._release_nav()
            self._nav_key = key
            self.on_nav_key(key, True)
        # A held button is sent again and again; let go if the release never arrives.
        self._cancel(self._nav_timer)
        self._nav_timer = self.clock.call_later(NAV_RELEASE_S, self._release_nav)

    def _release_nav(self) -> None:
        self._cancel(self._nav_timer)
        self._nav_timer = None
        if self._nav_key is not None:
            key, self._nav_key = self._nav_key, None
            self.on_nav_key(key, False)

    # Housekeeping

    def _poll(self) -> None:
        self._cancel(self._poll_timer)
        self._poll_timer = self.clock.call_later(self.cec.poll_s, self._poll)
        if self.bus.connected:
            self._query_power()
            if self._address is not None:
                self.bus.send(f"tx {self._address:x}{BROADCAST:x}:{Opcode.REQUEST_ACTIVE_SOURCE:02x}")
        self._notify()

    def _query_power(self) -> None:
        # libcec answers "pow" from its own cache for a while, with nothing on the bus to read.
        # A raw frame always goes out; it needs this PC's address, which the first "pow" reveals.
        if self._address is None:
            self.bus.send("pow 0")
        else:
            self.bus.send(f"tx {self._address:x}{TV:x}:{Opcode.GIVE_POWER_STATUS:02x}")

    def _snapshot(self) -> tuple[Power, Source, bool]:
        return self.power, self._source, self.bus.connected

    def _notify(self) -> None:
        snapshot = self._snapshot()
        if snapshot == self._reported:
            return
        self._reported = snapshot
        try:
            self.on_change()
        except Exception:
            log.exception("Reporting the TV state change failed")

    @staticmethod
    def _cancel(timer: Handle | None) -> None:
        if timer is not None:
            timer.cancel()

    def _cancel_all(self, timers: list[Handle]) -> None:
        for timer in timers:
            timer.cancel()
        timers.clear()
