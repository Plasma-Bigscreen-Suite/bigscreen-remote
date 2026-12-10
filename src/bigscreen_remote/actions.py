"""What a button can do: send keys, run a command, send a CEC command, call a D-Bus method.

A new kind of action is one spec class and one `register` call."""

import logging
import math
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import busnames, keycodes
from .cec.frames import Frame, FrameError
from .ports import BusCaller, CommandRunner, KeySink, TvPort, WindowPort

log = logging.getLogger(__name__)

CEC_NAMED = frozenset({"on", "standby", "as", "volup", "voldown", "mute"})
_CEC_COMMANDS = {"on": "on 0", "standby": "standby 0"}
DEFAULT_COMMAND_TIMEOUT_S = 10.0
DBUS_TIMEOUT_S = 5.0
DBUS_ARGS_MAX = 255  # the longest D-Bus signature
# In the text arguments of a dbus action, this becomes an identifier made up for that press.
ID_PLACEHOLDER = "{id}"
_INT32 = range(-(2**31), 2**31)
_INT64 = range(-(2**63), 2**63)
_DBUS_SETTINGS = {
    "service": busnames.bus_name,
    "path": busnames.object_path,
    "interface": busnames.interface_name,
    "method": busnames.member_name,
}


class ActionError(ValueError):
    """An action in the config is wrong. The message starts with where it is."""


@dataclass(frozen=True)
class KeysSpec:
    codes: tuple[int, ...]


@dataclass(frozen=True)
class CommandSpec:
    argv: tuple[str, ...]
    timeout_s: float = DEFAULT_COMMAND_TIMEOUT_S


@dataclass(frozen=True)
class CecSpec:
    command: str


@dataclass(frozen=True)
class DbusSpec:
    """One method call on the session bus. `signature` has one D-Bus type per argument."""

    service: str
    path: str
    interface: str
    method: str
    signature: str = ""
    args: tuple[str | int | float | bool, ...] = ()


@dataclass(frozen=True)
class NothingSpec:
    """The button is taken and does nothing."""


@dataclass(frozen=True)
class FocusSpec:
    """Bring an application back to the front. `which` is "previous": the one that was in front
    before the home screen."""

    which: str


ActionSpec = KeysSpec | CommandSpec | CecSpec | DbusSpec | NothingSpec | FocusSpec

Parser = Callable[[Mapping[str, Any], str], Any]
Runner = Callable[["ActionRunner", Any, str], None]

# Action key in the config -> (parser, the other settings that action accepts).
_TYPES: dict[str, tuple[Parser, frozenset[str]]] = {}
_RUNNERS: dict[type, Runner] = {}


def register(
    key: str, spec_type: type, *, parse: Parser, run: Runner, options: frozenset[str] = frozenset()
) -> None:
    """Add a kind of action: `key` names it in the config, `parse` turns its table into a
    `spec_type`, `run` carries it out."""
    _TYPES[key] = (parse, options)
    _RUNNERS[spec_type] = run


def parse_action(table: object, path: str) -> Any:
    if not isinstance(table, Mapping):
        raise ActionError(f'{path}: must be a table such as {{ keys = ["KEY_ENTER"] }}')
    kinds = [key for key in table if key in _TYPES]
    known = ", ".join(_TYPES)
    if len(kinds) > 1:
        raise ActionError(f"{path}: only one of {known} is allowed, found {', '.join(kinds)}")
    if not kinds:
        if table:
            raise ActionError(f"{path}: unknown action '{next(iter(table))}' (expected one of {known})")
        raise ActionError(f"{path}: needs one of {known}")
    parse, options = _TYPES[kinds[0]]
    for key in table:
        if key != kinds[0] and key not in options:
            raise ActionError(f"{path}: unknown setting '{key}' for a {kinds[0]} action")
    return parse(table, path)


def _parse_keys(table: Mapping[str, Any], path: str) -> KeysSpec:
    names = table["keys"]
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ActionError(f"{path}: keys must be a list of key names")
    if not names:
        raise ActionError(f"{path}: keys needs at least one key")
    codes = []
    for name in names:
        try:
            codes.append(keycodes.code(name))
        except KeyError:
            raise ActionError(f"{path}: unknown key '{name}'") from None
    return KeysSpec(tuple(codes))


def _parse_command(table: Mapping[str, Any], path: str) -> CommandSpec:
    argv = table["command"]
    if not isinstance(argv, list) or not all(isinstance(arg, str) for arg in argv):
        raise ActionError(f"{path}: command must be a list of strings, the program then its arguments")
    if not argv:
        raise ActionError(f"{path}: command needs at least one string, the program to run")
    timeout = table.get("timeout_s", DEFAULT_COMMAND_TIMEOUT_S)
    if isinstance(timeout, bool) or not isinstance(timeout, int | float) or timeout <= 0:
        raise ActionError(f"{path}: timeout_s must be a number greater than 0")
    return CommandSpec(tuple(argv), float(timeout))


def _parse_cec(table: Mapping[str, Any], path: str) -> CecSpec:
    command = table["cec"]
    if not isinstance(command, str):
        raise ActionError(f"{path}: cec must be text")
    words = command.split()
    if len(words) == 2 and words[0].lower() == "tx":
        try:
            return CecSpec(f"tx {Frame.parse(words[1]).encode()}")
        except FrameError:
            raise ActionError(f"{path}: invalid CEC frame '{words[1]}'") from None
    if command.strip() not in CEC_NAMED:
        names = ", ".join(sorted(CEC_NAMED))
        raise ActionError(f"{path}: unknown CEC command '{command}' (expected {names} or \"tx <frame>\")")
    return CecSpec(command.strip())


def _dbus_type(value: Any) -> str:
    """The D-Bus type an argument is sent as; "" if it cannot be sent."""
    if isinstance(value, bool):
        return "b"
    if isinstance(value, str):
        return "" if "\0" in value else "s"
    if isinstance(value, int):
        return "i" if value in _INT32 else "x" if value in _INT64 else ""
    if isinstance(value, float):
        return "d" if math.isfinite(value) else ""
    return ""


def _parse_dbus(table: Mapping[str, Any], path: str) -> DbusSpec:
    call = table["dbus"]
    path = f"{path}.dbus"
    if not isinstance(call, Mapping):
        raise ActionError(f"{path}: must be a table with service, path, interface and method")
    problems = [
        f"{path}.{key}: unknown setting" for key in call if key not in _DBUS_SETTINGS and key != "args"
    ]
    names = {}
    for key, check in _DBUS_SETTINGS.items():
        if key not in call:
            problems.append(f"{path}.{key}: is required")
            continue
        try:
            names[key] = check(call[key])
        except ValueError as error:
            problems.append(f"{path}.{key}: {error}")
    args = call.get("args", [])
    types = []
    if not isinstance(args, list):
        problems.append(f"{path}.args: must be a list")
    elif len(args) > DBUS_ARGS_MAX:
        problems.append(f"{path}.args: must have at most {DBUS_ARGS_MAX} arguments")
    else:
        types = [_dbus_type(arg) for arg in args]
        problems += [
            f"{path}.args[{index}]: must be text, a whole number that fits in 64 bits, a number or true/false"
            for index, kind in enumerate(types)
            if not kind
        ]
    if problems:
        raise ActionError("\n".join(problems))
    return DbusSpec(**names, signature="".join(types), args=tuple(args))


def _parse_nothing(table: Mapping[str, Any], path: str) -> NothingSpec:
    if table["nothing"] is not True:
        raise ActionError(f"{path}: nothing must be true")
    return NothingSpec()


def _parse_focus(table: Mapping[str, Any], path: str) -> FocusSpec:
    if not isinstance(table["focus"], str) or table["focus"] != "previous":
        raise ActionError(f'{path}: focus must be "previous"')
    return FocusSpec("previous")


class ActionRunner:
    """Carries out actions. A failing action is logged and never raises."""

    def __init__(
        self,
        *,
        sink: KeySink,
        tv: TvPort,
        commands: CommandRunner,
        bus: BusCaller | None = None,
        windows: WindowPort | None = None,
        new_id: Callable[[], str] = lambda: str(uuid.uuid4()),
    ) -> None:
        self.sink = sink
        self.tv = tv
        self.commands = commands
        self.bus = bus
        self.windows = windows
        self.new_id = new_id
        # Set while a quiet action runs (see `run`).
        self.quiet = False

    def run(self, spec: Any, *, owner: str, quiet: bool = False) -> None:
        """Carry out `spec`. `quiet`: it only finishes what another action began (a button's
        release after its hold), so a D-Bus call starts no service and its failure is only
        logged at info level."""
        self.quiet = quiet
        try:
            _RUNNERS[type(spec)](self, spec, owner)
        except Exception:
            log.exception("Action of button %s failed: %s", owner, spec)
        finally:
            self.quiet = False


def _run_keys(runner: ActionRunner, spec: KeysSpec, owner: str) -> None:
    for code in spec.codes:
        runner.sink.press(code)
    for code in reversed(spec.codes):
        runner.sink.release(code)


def _run_command(runner: ActionRunner, spec: CommandSpec, owner: str) -> None:
    if not runner.commands.start(spec.argv, timeout_s=spec.timeout_s, owner=owner):
        log.warning("Command of button %s not started: %s", owner, " ".join(spec.argv))


def _run_cec(runner: ActionRunner, spec: CecSpec, owner: str) -> None:
    runner.tv.send(_CEC_COMMANDS.get(spec.command, spec.command))


def _run_dbus(runner: ActionRunner, spec: DbusSpec, owner: str) -> None:
    # One identifier per press, the same in every argument. Nothing else is ever filled in.
    fresh = runner.new_id()
    args = [arg.replace(ID_PLACEHOLDER, fresh) if isinstance(arg, str) else arg for arg in spec.args]
    started = runner.bus is not None and runner.bus.call(
        spec.service,
        spec.path,
        spec.interface,
        spec.method,
        spec.signature,
        args,
        timeout_s=DBUS_TIMEOUT_S,
        owner=owner,
        quiet=runner.quiet,
    )
    if not started:
        log.warning(
            "D-Bus call of button %s not made, there is no session bus: %s.%s",
            owner,
            spec.interface,
            spec.method,
        )


def _run_focus(runner: ActionRunner, spec: FocusSpec, owner: str) -> None:
    if runner.windows is None or not runner.windows.focus_previous():
        log.warning("Button %s: cannot bring back the previous app: KWin is not reachable", owner)


register("keys", KeysSpec, parse=_parse_keys, run=_run_keys)
register("command", CommandSpec, parse=_parse_command, run=_run_command, options=frozenset({"timeout_s"}))
register("cec", CecSpec, parse=_parse_cec, run=_run_cec)
register("dbus", DbusSpec, parse=_parse_dbus, run=_run_dbus)
register("nothing", NothingSpec, parse=_parse_nothing, run=lambda runner, spec, owner: None)
register("focus", FocusSpec, parse=_parse_focus, run=_run_focus)
