"""What a button can do: send keys, run a command, send a CEC command.

A new kind of action is one spec class and one `register` call."""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import keycodes
from .cec.frames import Frame, FrameError
from .ports import CommandRunner, KeySink, TvPort

log = logging.getLogger(__name__)

CEC_NAMED = frozenset({"on", "standby", "as", "volup", "voldown", "mute"})
_CEC_COMMANDS = {"on": "on 0", "standby": "standby 0"}
DEFAULT_COMMAND_TIMEOUT_S = 10.0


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
class NothingSpec:
    """The button is taken and does nothing."""


ActionSpec = KeysSpec | CommandSpec | CecSpec | NothingSpec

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


def _parse_nothing(table: Mapping[str, Any], path: str) -> NothingSpec:
    if table["nothing"] is not True:
        raise ActionError(f"{path}: nothing must be true")
    return NothingSpec()


class ActionRunner:
    """Carries out actions. A failing action is logged and never raises."""

    def __init__(self, *, sink: KeySink, tv: TvPort, commands: CommandRunner) -> None:
        self.sink = sink
        self.tv = tv
        self.commands = commands

    def run(self, spec: Any, *, owner: str) -> None:
        try:
            _RUNNERS[type(spec)](self, spec, owner)
        except Exception:
            log.exception("Action of button %s failed: %s", owner, spec)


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


register("keys", KeysSpec, parse=_parse_keys, run=_run_keys)
register("command", CommandSpec, parse=_parse_command, run=_run_command, options=frozenset({"timeout_s"}))
register("cec", CecSpec, parse=_parse_cec, run=_run_cec)
register("nothing", NothingSpec, parse=_parse_nothing, run=lambda runner, spec, owner: None)
