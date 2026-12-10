"""The config file: TOML in, frozen dataclasses out.

Every problem in a file is reported at once, each with the place it was found."""

import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import busnames, keycodes
from .actions import ActionError, parse_action
from .cec.frames import UserControl

VOLUME_TARGETS = ("tv", "audio", "auto")
# States a `when` entry can test without a [state.NAME] table. A table of the same name wins, so
# a file written before a name was built in keeps its meaning.
#   previous_app: "true" while the home screen is in front and the app that was in front before
#   it is still open, else "false".
BUILTIN_STATES = frozenset({"previous_app"})
OSD_NAME_MAX = 14  # CEC limit


def _default_navigation() -> dict[int, int]:
    return {
        UserControl.UP: keycodes.code("KEY_UP"),
        UserControl.DOWN: keycodes.code("KEY_DOWN"),
        UserControl.LEFT: keycodes.code("KEY_LEFT"),
        UserControl.RIGHT: keycodes.code("KEY_RIGHT"),
        UserControl.SELECT: keycodes.code("KEY_ENTER"),
        UserControl.EXIT: keycodes.code("KEY_BACK"),
        UserControl.ROOT_MENU: keycodes.code("KEY_HOMEPAGE"),
    }


class ConfigError(Exception):
    """The config is not usable. `errors` has one line per problem."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("\n".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class DeviceConfig:
    vendor: int = 0x1915
    product: int = 0x1025


@dataclass(frozen=True)
class Timing:
    hold_ms: int = 600
    ramp_delay_ms: int = 400
    ramp_period_ms: int = 300
    # How long after a short press a second one still makes a double tap.
    double_ms: int = 300


@dataclass(frozen=True)
class CecConfig:
    client: str = "cec-client"
    osd_name: str = "Bigscreen"
    volume_target: str = "auto"
    poll_s: float = 30.0
    navigation_enabled: bool = True
    navigation: Mapping[int, int] = field(default_factory=_default_navigation)


@dataclass(frozen=True)
class VolumeKeys:
    up: int = keycodes.code("KEY_VOLUMEUP")
    down: int = keycodes.code("KEY_VOLUMEDOWN")
    mute: int = keycodes.code("KEY_MUTE")


@dataclass(frozen=True)
class WakeConfig:
    enabled: bool = True
    timeout_s: float = 15.0
    reassert_s: tuple[float, ...] = (2.0, 6.0)


@dataclass(frozen=True)
class SleepConfig:
    standby_tv_on_suspend: bool = True
    resume_commands: tuple[tuple[str, ...], ...] = ()
    reclaim_gaps_s: tuple[float, ...] = (2.0, 4.0, 8.0, 16.0, 32.0, 64.0)
    resume_delay_s: float = 5.0


@dataclass(frozen=True)
class Binding:
    """What a button does. `press` runs as it goes down, before it is known whether it is a tap or a
    hold; `release` runs as it is let go after `hold` ran (never after a tap). Both need `hold`.
    `double` runs at the second of two short presses within `double_ms`; the button's single tap
    then waits that long to be sure no second press comes."""

    tap: tuple[Any, ...] = ()
    hold: tuple[Any, ...] = ()
    repeat: bool = False
    press: tuple[Any, ...] = ()
    release: tuple[Any, ...] = ()
    double: tuple[Any, ...] = ()


@dataclass(frozen=True)
class StateConfig:
    """A D-Bus property on the session bus whose value a button's `when` list can test."""

    service: str
    path: str
    interface: str
    property: str


@dataclass(frozen=True)
class Condition:
    """Applies `binding` while the state called `state` has one of `values`. A binding of None
    (`normal = true`) leaves the key as it is with no button on it, and ends the search. With
    `inherit`, the gestures `binding` does not set are the button's own, as they would be without
    the entry."""

    state: str
    values: tuple[str, ...]
    binding: Binding | None
    inherit: bool = False


def _inherited(entry: Binding, base: Binding | None) -> Binding:
    """`entry` over `base`: its tap, hold and double replace those of `base`, and the rest of `base`
    stays. A hold comes with its own press and release, and a tap with its own repeat; a tap that
    repeats is kept only while nothing else is set beside it."""
    if base is None:
        return entry
    tap, double = entry.tap or base.tap, entry.double or base.double
    hold, press, release = (
        (entry.hold, entry.press, entry.release) if entry.hold else (base.hold, base.press, base.release)
    )
    repeat = (entry.repeat if entry.tap else base.repeat) and not hold and not double
    return Binding(tap, hold, repeat, press, release, double)


def _unknown(name: str) -> str | None:
    return None


@dataclass(frozen=True)
class Button:
    name: str
    key: int
    global_: Binding | None = None
    apps: Mapping[str, Binding] = field(default_factory=dict)
    default: Binding | None = None
    when: tuple[Condition, ...] = ()

    def binding_for(self, app: str | None, state: Callable[[str], str | None] = _unknown) -> Binding | None:
        """The binding that applies while `app` has the focus, or None for the key as normal.
        `state` gives the value of a named state, or None while it is not known; the first `when`
        entry that holds wins."""
        for condition in self.when:
            if state(condition.state) in condition.values:
                if condition.inherit:
                    return _inherited(condition.binding, self._own(app))
                return condition.binding
        return self._own(app)

    def _own(self, app: str | None) -> Binding | None:
        """The binding that applies with no `when` entry."""
        if self.global_ is not None:
            return self.global_
        if app is not None and app in self.apps:
            return self.apps[app]
        return self.default


@dataclass(frozen=True)
class Config:
    device: DeviceConfig = field(default_factory=DeviceConfig)
    timing: Timing = field(default_factory=Timing)
    cec: CecConfig = field(default_factory=CecConfig)
    volume: VolumeKeys = field(default_factory=VolumeKeys)
    wake: WakeConfig = field(default_factory=WakeConfig)
    sleep: SleepConfig = field(default_factory=SleepConfig)
    buttons: Mapping[int, Button] = field(default_factory=dict)
    states: Mapping[str, StateConfig] = field(default_factory=dict)


class _Invalid(ValueError):
    """A value failed its check; the message says what it must be."""


Check = Callable[[Any], Any]


def _integer(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _Invalid("must be an integer")
    return value


def _positive_int(value: Any) -> int:
    if _integer(value) <= 0:
        raise _Invalid("must be greater than 0")
    return value


def _u16(value: Any) -> int:
    if not 0 <= _integer(value) <= 0xFFFF:
        raise _Invalid("must be between 0 and 65535")
    return value


def _positive(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _Invalid("must be a number")
    if value <= 0:
        raise _Invalid("must be greater than 0")
    return float(value)


def _boolean(value: Any) -> bool:
    if not isinstance(value, bool):
        raise _Invalid("must be true or false")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _Invalid("must be text that is not empty")
    return value


def _osd_name(value: Any) -> str:
    if len(_text(value)) > OSD_NAME_MAX:
        raise _Invalid(f"must be at most {OSD_NAME_MAX} characters")
    return value


def _volume_target(value: Any) -> str:
    if value not in VOLUME_TARGETS:
        raise _Invalid("must be one of " + ", ".join(f'"{target}"' for target in VOLUME_TARGETS))
    return value


def _key(value: Any) -> int:
    if not isinstance(value, str):
        raise _Invalid("must be a key name such as KEY_ENTER")
    try:
        return keycodes.code(value)
    except KeyError:
        raise _Invalid(f"unknown key '{value}'") from None


def _positive_list(value: Any) -> tuple[float, ...]:
    try:
        if not isinstance(value, list):
            raise _Invalid("")
        return tuple(_positive(item) for item in value)
    except _Invalid:
        raise _Invalid("must be a list of numbers greater than 0") from None


def _commands(value: Any) -> tuple[tuple[str, ...], ...]:
    ok = isinstance(value, list) and all(
        isinstance(argv, list) and argv and all(isinstance(arg, str) for arg in argv) for argv in value
    )
    if not ok:
        raise _Invalid('must be a list of commands, each a list of strings such as ["true"]')
    return tuple(tuple(argv) for argv in value)


class _Section:
    """Reads the settings of one table, collecting errors instead of stopping at the first."""

    def __init__(self, table: Any, path: str, errors: list[str]) -> None:
        self.path = path
        self.errors = errors
        self.values: dict[str, Any] = {}
        self.seen: set[str] = set()
        if isinstance(table, Mapping):
            self.table = table
        else:
            self.table = {}
            errors.append(f"{path}: must be a table")
            self.seen = None  # type: ignore[assignment]

    def get(self, key: str, check: Check, default: Any) -> Any:
        if self.seen is not None:
            self.seen.add(key)
        if key not in self.table:
            return default
        try:
            return check(self.table[key])
        except ValueError as error:  # _Invalid, or what a check in busnames raises
            self.errors.append(f"{self.path}.{key}: {error}")
            return default

    def raw(self, key: str) -> Any:
        self.seen.add(key)
        return self.table.get(key)

    def finish(self) -> None:
        for key in self.table:
            if key not in self.seen:
                self.errors.append(f"{self.path}.{key}: unknown setting")


def _actions(value: Any, path: str, errors: list[str]) -> tuple[Any, ...]:
    items = value if isinstance(value, list) else [value]
    specs = []
    for index, item in enumerate(items):
        try:
            specs.append(parse_action(item, f"{path}[{index}]" if isinstance(value, list) else path))
        except ActionError as error:
            errors.extend(str(error).splitlines())
    return tuple(specs)


def _binding(table: Any, path: str, errors: list[str]) -> Binding | None:
    before = len(errors)
    section = _Section(table, path, errors)
    if section.seen is None:
        return None
    slots = {
        slot: _actions(section.raw(slot), f"{path}.{slot}", errors) if slot in section.table else ()
        for slot in ("tap", "hold", "press", "release", "double")
    }
    repeat = section.get("repeat", _boolean, False)
    section.finish()
    if len(errors) == before:
        if not slots["tap"] and not slots["hold"] and not slots["double"]:
            errors.append(f"{path}: needs tap, hold or double")
        elif repeat and (slots["hold"] or slots["double"] or not slots["tap"]):
            errors.append(f"{path}.repeat: only allowed with tap alone")
        for slot in ("press", "release"):
            if slots[slot] and not slots["hold"]:
                errors.append(f"{path}.{slot}: only allowed with hold")
    return Binding(slots["tap"], slots["hold"], repeat, slots["press"], slots["release"], slots["double"])


_CONDITION_KEYS = ("state", "equals", "in", "normal", "inherit")
# What an action entry has and a `normal = true` entry cannot: the key is left as it is.
_NORMAL_EXCLUDES = ("tap", "hold", "double", "repeat", "press", "release", "inherit")


def _condition(table: Any, path: str, states: Mapping[str, Any], errors: list[str]) -> Condition | None:
    if not isinstance(table, Mapping):
        errors.append(f'{path}: must be a table such as {{ state = "NAME", equals = "value", tap = ACTION }}')
        return None
    before = len(errors)
    name = table.get("state")
    if not isinstance(name, str):
        errors.append(f"{path}.state: is required, the name of a [state.NAME] table")
    elif name not in states and name not in BUILTIN_STATES:
        errors.append(f"{path}.state: there is no [state.{name}] table")
    values: tuple[str, ...] = ()
    if ("equals" in table) == ("in" in table):
        errors.append(f'{path}: needs either equals = "value" or in = ["value", ...]')
    elif "equals" in table:
        if isinstance(table["equals"], str):
            values = (table["equals"],)
        else:
            errors.append(f"{path}.equals: must be text")
    else:
        listed = table["in"]
        if isinstance(listed, list) and listed and all(isinstance(value, str) for value in listed):
            values = tuple(listed)
        else:
            errors.append(f"{path}.in: must be a list of at least one text value")
    inherit = table.get("inherit", False)
    if not isinstance(inherit, bool):
        errors.append(f"{path}.inherit: must be true or false")
    if "normal" in table:
        binding = None
        if table["normal"] is not True:
            errors.append(f"{path}.normal: must be true; leave it out for an action")
        elif any(key in table for key in _NORMAL_EXCLUDES):
            errors.append(
                f"{path}: normal = true leaves the key as it is; "
                "it takes no tap, hold, double, repeat, press, release or inherit"
            )
        for key in table:
            if key not in _CONDITION_KEYS and key not in _NORMAL_EXCLUDES:
                errors.append(f"{path}.{key}: unknown setting")
    else:
        binding = _binding(
            {key: value for key, value in table.items() if key not in _CONDITION_KEYS}, path, errors
        )
    if len(errors) > before:
        return None
    return Condition(name, values, binding, inherit)


def _conditions(value: Any, path: str, states: Mapping[str, Any], errors: list[str]) -> tuple[Condition, ...]:
    if not isinstance(value, list) or not value:
        errors.append(f"{path}: must be a list of at least one table")
        return ()
    found = (_condition(table, f"{path}[{index}]", states, errors) for index, table in enumerate(value))
    return tuple(condition for condition in found if condition is not None)


_STATE_SETTINGS = {
    "service": busnames.bus_name,
    "path": busnames.object_path,
    "interface": busnames.interface_name,
    "property": busnames.member_name,
}


def _state(name: str, table: Any, errors: list[str]) -> StateConfig | None:
    path = f"state.{name}"
    before = len(errors)
    if not name.strip():
        errors.append("state: the name of a state must not be empty")
    section = _Section(table, path, errors)
    if section.seen is None:
        return None
    values = {}
    for key, check in _STATE_SETTINGS.items():
        if key not in section.table:
            errors.append(f"{path}.{key}: is required")
        values[key] = section.get(key, check, None)
    section.finish()
    return StateConfig(**values) if len(errors) == before else None


def _button(name: str, table: Any, states: Mapping[str, Any], errors: list[str]) -> Button | None:
    path = f"buttons.{name}"
    section = _Section(table, path, errors)
    if section.seen is None:
        return None
    if "key" not in section.table:
        errors.append(f"{path}.key: is required")
    key = section.get("key", _key, None)
    has_global = "global" in section.table
    has_local = "apps" in section.table or "default" in section.table
    global_ = _binding(section.raw("global"), f"{path}.global", errors) if has_global else None
    default = (
        _binding(section.raw("default"), f"{path}.default", errors) if "default" in section.table else None
    )
    apps: dict[str, Binding] = {}
    if "apps" in section.table:
        apps_table = section.raw("apps")
        if not isinstance(apps_table, Mapping):
            errors.append(f"{path}.apps: must be a table")
        else:
            for app, binding_table in apps_table.items():
                if not app.strip():
                    errors.append(f"{path}.apps: app ID must not be empty")
                    continue
                binding = _binding(binding_table, f'{path}.apps."{app}"', errors)
                if binding is not None:
                    apps[app] = binding
    has_when = "when" in section.table
    when = _conditions(section.raw("when"), f"{path}.when", states, errors) if has_when else ()
    section.finish()
    if has_global and has_local:
        errors.append(
            f"{path}: has a global binding, so it cannot also have per-app bindings "
            '(remove "global" or remove "apps"/"default")'
        )
    elif not has_global and not has_local and not has_when:
        errors.append(f"{path}: needs a global binding or per-app bindings")
    if key is None:
        return None
    return Button(name, key, global_, apps, default, when)


def _navigation(table: Any, errors: list[str]) -> tuple[bool, dict[int, int]]:
    keys = _default_navigation()
    section = _Section(table, "cec.navigation", errors)
    enabled = section.get("enabled", _boolean, True)
    if "keys" in section.table:
        keys_table = section.raw("keys")
        if not isinstance(keys_table, Mapping):
            errors.append("cec.navigation.keys: must be a table")
        else:
            for button, key_name in keys_table.items():
                path = f"cec.navigation.keys.{button}"
                if button.upper() not in UserControl.__members__:
                    names = ", ".join(member.lower() for member in UserControl.__members__)
                    errors.append(f"{path}: unknown CEC button (expected one of {names})")
                    continue
                try:
                    keys[UserControl[button.upper()]] = _key(key_name)
                except _Invalid as error:
                    errors.append(f"{path}: {error}")
    section.finish()
    return enabled, keys


def parse(text: str) -> Config:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError([f"config: invalid TOML: {error}"]) from None
    errors: list[str] = []
    sections = ("device", "timing", "cec", "volume", "wake", "sleep", "buttons", "state")
    for name in data:
        if name not in sections:
            errors.append(f"{name}: unknown section")

    def section(name: str) -> _Section:
        return _Section(data.get(name, {}), name, errors)

    s = section("device")
    device = DeviceConfig(s.get("vendor", _u16, 0x1915), s.get("product", _u16, 0x1025))
    s.finish()

    s = section("timing")
    timing = Timing(
        s.get("hold_ms", _positive_int, 600),
        s.get("ramp_delay_ms", _positive_int, 400),
        s.get("ramp_period_ms", _positive_int, 300),
        s.get("double_ms", _positive_int, 300),
    )
    s.finish()

    s = section("cec")
    enabled, navigation = _navigation(s.raw("navigation") if "navigation" in s.table else {}, errors)
    cec = CecConfig(
        s.get("client", _text, "cec-client"),
        s.get("osd_name", _osd_name, "Bigscreen"),
        s.get("volume_target", _volume_target, "auto"),
        s.get("poll_s", _positive, 30.0),
        enabled,
        navigation,
    )
    s.finish()

    s = section("volume")
    defaults = VolumeKeys()
    volume = VolumeKeys(
        s.get("up", _key, defaults.up), s.get("down", _key, defaults.down), s.get("mute", _key, defaults.mute)
    )
    s.finish()
    used: dict[int, str] = {}
    for name in ("up", "down", "mute"):
        code = getattr(volume, name)
        if code in used:
            errors.append(f"volume.{name}: {keycodes.name(code)} is already used by {used[code]}")
        else:
            used[code] = f"volume.{name}"

    s = section("wake")
    wake = WakeConfig(
        s.get("enabled", _boolean, True),
        s.get("timeout_s", _positive, 15.0),
        s.get("reassert_s", _positive_list, (2.0, 6.0)),
    )
    s.finish()

    s = section("sleep")
    sleep = SleepConfig(
        s.get("standby_tv_on_suspend", _boolean, True),
        s.get("resume_commands", _commands, ()),
        s.get("reclaim_gaps_s", _positive_list, SleepConfig().reclaim_gaps_s),
        s.get("resume_delay_s", _positive, 5.0),
    )
    s.finish()

    states: dict[str, StateConfig] = {}
    states_table = data.get("state", {})
    if not isinstance(states_table, Mapping):
        errors.append("state: must be a table")
        states_table = {}
    for name, table in states_table.items():
        state = _state(name, table, errors)
        if state is not None:
            states[name] = state

    buttons: dict[int, Button] = {}
    buttons_table = data.get("buttons", {})
    if not isinstance(buttons_table, Mapping):
        errors.append("buttons: must be a table")
        buttons_table = {}
    for name, table in buttons_table.items():
        # A reference is checked against every name that was written, also one with a mistake
        # in its table, so that mistake is not reported a second time as a missing state.
        button = _button(name, table, states_table, errors)
        if button is None:
            continue
        if button.key in buttons:
            other = buttons[button.key].name
            errors.append(
                f"buttons.{name}.key: {keycodes.name(button.key)} is already used by buttons.{other}"
            )
        else:
            buttons[button.key] = button

    if errors:
        raise ConfigError(errors)
    return Config(device, timing, cec, volume, wake, sleep, buttons, states)


def load(path: Path) -> Config:
    try:
        data = path.read_bytes()
    except OSError as error:
        raise ConfigError([f"config: cannot read {path}: {error.strerror}"]) from None
    try:
        text = data.decode()
    except UnicodeDecodeError:
        raise ConfigError(["config: invalid TOML: the file is not UTF-8 text"]) from None
    return parse(text)
