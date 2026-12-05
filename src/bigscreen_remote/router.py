"""Decides what each key of the remote does.

The decision for a key is made when it is pressed and kept until it is released, so a press and
its release always go the same way, whatever changes in between: the focused app, or a state
that a `when` condition tests.

A key does what it normally does wherever nothing else is set for it: a volume key changes the
volume, any other key is passed on. That holds for a button with no action in the app that is
open, and for the short press of a button that only has a hold action."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from . import keycodes
from .config import Binding, Config
from .ports import AppTracker, Clock, Handle, InputEvent, KeySink, StateSource, TvPort, VolumeStep

log = logging.getLogger(__name__)

PRESS, RELEASE, REPEAT = 1, 0, 2


class _Kind(Enum):
    FORWARD = "forward"
    SWALLOW = "swallow"
    VOLUME = "volume"
    BUTTON = "button"


@dataclass
class _Held:
    """A key that is down, and what was decided for it."""

    kind: _Kind
    timer: Handle | None = None
    binding: Binding | None = None
    owner: str = ""
    hold_fired: bool = False


class Router:
    def __init__(
        self,
        config: Config,
        *,
        sink: KeySink,
        tv: TvPort,
        apps: AppTracker,
        actions,
        clock: Clock,
        states: StateSource | None = None,
    ) -> None:
        self.config = config
        self.sink = sink
        self.tv = tv
        self.apps = apps
        self.actions = actions
        self.clock = clock
        self.states = states
        self._held: dict[tuple[str, int], _Held] = {}
        self._capture: Callable[[str], None] | None = None

    def handle(self, event: InputEvent) -> None:
        if event.type != keycodes.EV_KEY:
            self._write(event)
        elif event.value == PRESS:
            self._press(event)
        elif event.value == REPEAT:
            self._repeat(event)
        else:
            self._release(event)

    def release_all(self) -> None:
        """Let go of everything: release forwarded keys, stop timers, and ignore the rest of each
        key that is still physically down, so its real release is not sent a second time."""
        for (device, code), held in self._held.items():
            self._cancel(held)
            if held.kind is _Kind.FORWARD:
                self._write(InputEvent(device, keycodes.EV_KEY, code, RELEASE))
                self._write(InputEvent(device, keycodes.EV_SYN, 0, 0))
            self._held[device, code] = _Held(_Kind.SWALLOW)

    def capture(self, listener: Callable[[str], None]) -> None:
        """Take the next key pressed instead of acting on it, and give its name to `listener`."""
        self._capture = listener

    def cancel_capture(self) -> None:
        self._capture = None

    def set_config(self, config: Config) -> None:
        self.release_all()
        self.config = config

    def _press(self, event: InputEvent) -> None:
        key = (event.device, event.code)
        if key in self._held:  # pressed again with no release in between
            self._cancel(self._held[key])
        if self._capture is not None:
            listener, self._capture = self._capture, None
            self._held[key] = _Held(_Kind.SWALLOW)
            try:
                listener(keycodes.name(event.code))
            except Exception:
                log.exception("Reporting the captured key failed")
            return
        if self._gated():
            self._held[key] = _Held(_Kind.SWALLOW)
            return
        button = self.config.buttons.get(event.code)
        binding = button.binding_for(self.apps.active_app, self._state) if button is not None else None
        if binding is None:
            step = self._volume_step(event.code)
            if step is not None:
                held = self._held[key] = _Held(_Kind.VOLUME)
                self._volume(held, step, self.config.timing.ramp_delay_ms)
            else:
                self._held[key] = _Held(_Kind.FORWARD)
                self._write(event)
            return
        held = self._held[key] = _Held(_Kind.BUTTON, binding=binding, owner=button.name)
        if binding.hold:
            held.timer = self.clock.call_later(self.config.timing.hold_ms / 1000, lambda: self._hold(held))
        else:
            self._run(held, binding.tap, "press")

    def _repeat(self, event: InputEvent) -> None:
        held = self._held.get((event.device, event.code))
        if held is None or held.kind is _Kind.FORWARD:
            self._write(event)
        elif held.kind is _Kind.BUTTON and held.binding.repeat:
            self._run(held, held.binding.tap, "press")

    def _release(self, event: InputEvent) -> None:
        held = self._held.pop((event.device, event.code), None)
        if held is None or held.kind is _Kind.FORWARD:
            self._write(event)
            return
        self._cancel(held)
        if held.kind is _Kind.BUTTON and held.binding.hold and not held.hold_fired:
            if held.binding.tap:
                self._run(held, held.binding.tap, "press")
            else:
                self._normal_tap(event.code)

    def _state(self, name: str) -> str | None:
        """The value of a state a `when` condition tests; None, which matches nothing, if it
        cannot be told."""
        if self.states is None:
            return None
        try:
            return self.states.value(name)
        except Exception:
            log.exception("Reading the state %s failed; its conditions do not apply", name)
            return None

    def _gated(self) -> bool:
        try:
            return self.tv.gate()
        except Exception:
            log.exception("TV state check failed; passing the key through")
            return False

    def _volume_step(self, code: int) -> VolumeStep | None:
        volume = self.config.volume
        return {volume.up: VolumeStep.UP, volume.down: VolumeStep.DOWN, volume.mute: VolumeStep.MUTE}.get(
            code
        )

    def _volume(self, held: _Held, step: VolumeStep, next_ms: int) -> None:
        if step is not VolumeStep.MUTE:
            period = self.config.timing.ramp_period_ms
            held.timer = self.clock.call_later(next_ms / 1000, lambda: self._volume(held, step, period))
        self._step(step)

    def _step(self, step: VolumeStep) -> None:
        try:
            self.tv.volume(step)
        except Exception:
            log.exception("Volume %s failed", step.value)

    def _normal_tap(self, code: int) -> None:
        """One short press of a key, as it would be with no button on it. It comes at the
        release, once it is known that the press was not a hold."""
        step = self._volume_step(code)
        if step is not None:
            self._step(step)
            return
        try:
            self.sink.press(code)
            self.sink.release(code)
        except OSError as error:
            log.warning("Could not send %s: %s", keycodes.name(code), error)

    def _hold(self, held: _Held) -> None:
        held.hold_fired = True
        held.timer = None
        self._run(held, held.binding.hold, "hold")

    def _run(self, held: _Held, specs, what: str) -> None:
        if specs:
            log.info("Button %s: %s", held.owner, what)
        for spec in specs:
            self.actions.run(spec, owner=held.owner)

    @staticmethod
    def _cancel(held: _Held) -> None:
        if held.timer is not None:
            held.timer.cancel()
            held.timer = None

    def _write(self, event: InputEvent) -> None:
        try:
            self.sink.write(event)
        except OSError as error:
            log.warning("Could not forward %s to %s: %s", keycodes.name(event.code), event.device, error)
