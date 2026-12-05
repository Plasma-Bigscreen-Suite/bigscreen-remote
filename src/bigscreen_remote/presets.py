"""The ready-made actions the settings app offers, and how an action in the config is shown.

Presets are data: `data/presets.toml` in the package, then the owner's own file."""

import logging
import re
import shlex
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from .actions import ActionError, parse_action

log = logging.getLogger(__name__)

ASKS = ("", "app", "key", "text")
# A value of each kind, to check that a preset builds a valid action.
SAMPLES = {"": "", "app": "app", "key": "KEY_A", "text": "text"}
_SETTINGS = {"id", "name", "group", "ask", "label", "action"}


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    group: str
    ask: str
    action: Mapping[str, Any]
    label: str = ""


def _data(name: str) -> Path:
    return Path(str(resources.files("bigscreen_remote").joinpath("data", name)))


def shipped_path() -> Path:
    return _data("presets.toml")


def default_buttons() -> dict[str, Any]:
    """The `buttons` table of a new install."""
    return tomllib.loads(_data("defaults.toml").read_text())["buttons"]


def load(paths: Iterable[Path]) -> list[Preset]:
    """Presets from each file that exists, a later one replacing an earlier one with its id.
    A file or an entry that is wrong is logged and left out."""
    found: dict[str, Preset] = {}
    for path in paths:
        try:
            data = tomllib.loads(path.read_text())
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            log.warning("%s: not used: invalid TOML or unreadable: %s", path, error)
            continue
        entries = data.get("preset", [])
        if not isinstance(entries, list) or not all(isinstance(entry, Mapping) for entry in entries):
            log.warning("%s: preset: must be a list of tables", path)
            continue
        for index, entry in enumerate(entries):
            try:
                preset = _preset(entry, f"preset[{index}]")
            except ValueError as error:
                log.warning("%s: %s", path, error)
            else:
                found[preset.id] = preset
    return list(found.values())


def _preset(entry: Mapping[str, Any], path: str) -> Preset:
    for key in entry:
        if key not in _SETTINGS:
            raise ValueError(f"{path}.{key}: unknown setting")
    for key in ("id", "name", "group"):
        if not isinstance(entry.get(key), str) or not entry[key].strip():
            raise ValueError(f"{path}.{key}: must be text that is not empty")
    ask, label, action = entry.get("ask", ""), entry.get("label", ""), entry.get("action")
    if ask not in ASKS:
        raise ValueError(f'{path}.ask: must be "app", "key" or "text"')
    if not isinstance(label, str):
        raise ValueError(f"{path}.label: must be text")
    if not isinstance(action, Mapping):
        raise ValueError(f"{path}.action: must be a table")
    preset = Preset(entry["id"], entry["name"], entry["group"], ask, action, label)
    if ask and _fill(action, ask, "") == action:
        raise ValueError(f"{path}.action: asks for a {ask} but has no {{{ask}}}")
    try:
        parse_action(build(preset, SAMPLES[ask]), f"{path}.action")
    except ActionError as error:
        raise ValueError(str(error)) from None
    return preset


def _fill(value: Any, ask: str, chosen: str) -> Any:
    if isinstance(value, str):
        return value.replace(f"{{{ask}}}", chosen)
    if isinstance(value, Mapping):
        return {key: _fill(item, ask, chosen) for key, item in value.items()}
    if isinstance(value, list):
        return [_fill(item, ask, chosen) for item in value]
    return value


def build(preset: Preset, value: str) -> dict[str, Any]:
    """The action table for `preset`, with `value` where the preset asks for one."""
    if not preset.ask:
        return dict(preset.action)
    if not value.strip():
        raise ValueError(f"{preset.name}: choose one first")
    value = _key_name(value.strip()) if preset.ask == "key" else value.strip()
    return _fill(preset.action, preset.ask, value)


def _key_name(typed: str) -> str:
    """A key as the config names it: F5 and f5 both mean KEY_F5."""
    name = typed.upper()
    return name if name.startswith(("KEY_", "BTN_")) else f"KEY_{name}"


def custom(kind: str, text: str) -> dict[str, Any]:
    """The action table for what the owner typed."""
    if kind == "keys":
        names = text.split()
        if not names:
            raise ValueError("type at least one key, such as LEFTCTRL F")
        return {"keys": [_key_name(name) for name in names]}
    if kind == "command":
        try:
            argv = shlex.split(text)
        except ValueError as error:
            raise ValueError(f"the command is not complete: {error}") from None
        if not argv:
            raise ValueError("type a command, such as kodi --fullscreen")
        return {"command": argv}
    if kind == "cec":
        if not text.strip():
            raise ValueError("type a CEC command, such as mute or tx 10:36")
        return {"cec": text.strip()}
    raise ValueError(f"unknown kind of action '{kind}'")


def _match(template: Any, actual: Any, ask: str, found: list[str]) -> bool:
    """Whether `actual` is `template` with one value in place of its placeholder."""
    if isinstance(template, str) and ask and f"{{{ask}}}" in template:
        if not isinstance(actual, str):
            return False
        pattern = "(.+)".join(re.escape(part) for part in template.split(f"{{{ask}}}"))
        match = re.fullmatch(pattern, actual, re.DOTALL)
        if match is None or len(set(match.groups()) | set(found)) != 1:
            return False
        found[:] = [match[1]]
        return True
    if isinstance(template, Mapping):
        return (
            isinstance(actual, Mapping)
            and template.keys() == actual.keys()
            and all(_match(item, actual[key], ask, found) for key, item in template.items())
        )
    if isinstance(template, list):
        return (
            isinstance(actual, list)
            and len(template) == len(actual)
            and all(_match(item, other, ask, found) for item, other in zip(template, actual, strict=True))
        )
    return template == actual


def _raw(action: Any) -> tuple[str, str, str]:
    """An action as the owner would type it: the kind, the text, and a label."""
    if isinstance(action, list):
        return "", "", f"{len(action)} actions (set in the file)"
    if isinstance(action, Mapping):
        keys, command, cec = action.get("keys"), action.get("command"), action.get("cec")
        if isinstance(keys, list) and all(isinstance(key, str) for key in keys):
            text = " ".join(keys)
            return "keys", text, f"Keys: {text}"
        if isinstance(command, list) and all(isinstance(arg, str) for arg in command):
            text = shlex.join(command)
            return "command", text, f"Run: {text}"
        if isinstance(cec, str):
            return "cec", cec, f"CEC: {cec}"
        call = action.get("dbus")
        if isinstance(call, Mapping) and isinstance(call.get("method"), str):
            # Not something to type with a remote, so it has a label and no text to edit.
            return "", "", f"D-Bus: {call['method']} on {call.get('service')}"
        if action.get("nothing") is True:
            return "", "", "Nothing"
    return "", "", "Set in the file"


def describe(action: Any, presets: Iterable[Preset], app_names: Mapping[str, str]) -> dict[str, str]:
    """How the settings app shows `action`: as the preset it came from, or as custom text."""
    kind, text, label = _raw(action)
    # A preset with nothing to fill in is the more exact match, so those are tried first.
    for preset in sorted(presets, key=lambda preset: bool(preset.ask)):
        found: list[str] = []
        if not _match(preset.action, action, preset.ask, found):
            continue
        value = found[0] if found else ""
        shown = app_names.get(value, value) if preset.ask == "app" else value
        if preset.label:
            label = preset.label.replace("{value}", shown)
        else:
            label = f"{preset.name}: {shown}" if preset.ask else preset.name
        return {"label": label, "preset": preset.id, "value": value, "custom": "", "text": text}
    return {"label": label, "preset": "", "value": "", "custom": kind, "text": text}
