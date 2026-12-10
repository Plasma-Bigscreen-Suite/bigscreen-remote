"""What the settings app can see and change: buttons, their actions, the timing, and the lights'
addresses.

The app sends one command at a time. Each is applied to the config file as it is on disk, the
result is checked the way the daemon checks it at start, and only then is the file replaced."""

import contextlib
import os
import shutil
import tomllib
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from . import __version__, back, keycodes, presets
from .apps import installed
from .config import ConfigError, Timing, VolumeKeys, parse
from .presets import Preset
from .tomlwriter import dumps

MARKER = "# Written by Remote Settings (bigscreen-remote). Comments added by hand are not kept.\n"
# The app is driven with these, so their plain press always stays what it is.
NAVIGATION_KEYS = frozenset(
    {
        "KEY_UP",
        "KEY_DOWN",
        "KEY_LEFT",
        "KEY_RIGHT",
        "KEY_ENTER",
        "KEY_KPENTER",
        "KEY_SELECT",
        "KEY_OK",
        "KEY_BACK",
        "KEY_ESC",
    }
)
SLOTS = ("tap", "hold", "press", "release", "double")
# These two belong to a hold: they run as the button goes down and as it is let go after a hold.
WITH_HOLD = ("press", "release")
LIGHTS_DEFAULTS: dict[str, Any] = {"hyperhdr": "", "ledfx": "", "wled": [], "switch_gap_s": 0.15}
_VOLUME = (("up", "Volume up"), ("down", "Volume down"), ("mute", "Mute"))
TIMINGS = ("hold_ms", "ramp_delay_ms", "ramp_period_ms", "double_ms")
_AS_NORMAL = {"label": "Works as normal", "preset": "", "value": "", "custom": "", "text": ""}

# The overlay actions: what a button does instead, for one gesture, while Glance shows a small
# overlay (a camera, a notification) that takes no keys. They are one `when` entry on the button,
# on the state below, with `inherit = true` so the button keeps the rest of what it does.
OVERLAY_STATE = "glance"
GLANCE_STATE = {
    "service": "org.bigscreen.Glance",
    "path": "/org/bigscreen/Glance",
    "interface": "org.bigscreen.Glance",
    "property": "State",
}
OVERLAY_ACTIONS = {"dismiss": "Dismiss the overlay", "expand": "Expand the overlay"}
OVERLAY_SLOTS = ("tap", "double", "hold")
_OVERLAY_TEST = {"state": OVERLAY_STATE, "equals": "passive", "inherit": True}


def overlay_action(command: str) -> dict[str, Any]:
    """Glance's `command` for the overlay on screen, as a dbus action."""
    request = f'{{"id": "{{id}}", "command": "{command}"}}'
    target = {key: GLANCE_STATE[key] for key in ("service", "path", "interface")}
    return {"dbus": {**target, "method": "Execute", "args": [request]}}


def _overlay_of(action: Any) -> str:
    """The overlay action `action` is, or ""."""
    return next((name for name in OVERLAY_ACTIONS if action == overlay_action(name)), "")


def _is_overlay_entry(entry: Any) -> bool:
    """Whether `entry` of a `when` list is the one this app writes for the overlay actions."""
    if not isinstance(entry, Mapping) or any(entry.get(key) != value for key, value in _OVERLAY_TEST.items()):
        return False
    slots = [key for key in entry if key not in _OVERLAY_TEST]
    return bool(slots) and all(slot in OVERLAY_SLOTS and _overlay_of(entry[slot]) for slot in slots)


def _overlay_index(when: list[Any]) -> int | None:
    return next((index for index, entry in enumerate(when) if _is_overlay_entry(entry)), None)


class _Refused(ValueError):
    """The command cannot be carried out; the message is for the owner."""


def _table(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _field(command: Mapping[str, Any], name: str) -> str:
    value = command.get(name)
    if not isinstance(value, str):
        raise _Refused(f"{name}: is missing")
    return value


class Settings:
    def __init__(
        self,
        *,
        config_path: Path,
        lights_path: Path,
        preset_paths: Iterable[Path],
        app_dirs: Iterable[Path],
        reload: Callable[[], str],
        active_app: Callable[[], str | None],
    ) -> None:
        self.config_path = config_path
        self.lights_path = lights_path
        self.preset_paths = list(preset_paths)
        self.app_dirs = list(app_dirs)
        self.reload = reload
        self.active_app = active_app

    # Reading

    def state(self) -> dict[str, Any]:
        """Everything the app shows, as plain JSON types."""
        text, data, error = self._read()
        known = presets.load(self.preset_paths)
        apps = installed(self.app_dirs)
        names = {app.id: app.name for app in apps}
        volume = _volume_keys(data)
        buttons = [
            self._button(name, table, known, names, volume)
            for name, table in _table(data.get("buttons")).items()
            if isinstance(table, Mapping)
        ]
        taken = {button["key"] for button in buttons}
        # A volume key with nothing set for it is shown all the same, ready to be given an action.
        for (_, title), key in zip(_VOLUME, volume, strict=True):
            if key not in taken:
                plain = {"scope": "global", "title": "In every app", **dict.fromkeys(SLOTS)}
                buttons.append(
                    {
                        "name": title,
                        "key": key,
                        "locked": "",
                        "role": "volume",
                        "saved": False,
                        "mode": "global",
                        "scopes": [plain],
                    }
                )
        timing = _table(data.get("timing"))
        defaults = Timing()
        return {
            "error": error,
            "version": __version__,
            "comments_at_risk": bool(text) and not text.startswith(MARKER),
            "active_app": self.active_app() or "",
            "buttons": buttons,
            "presets": [{"id": p.id, "name": p.name, "group": p.group, "ask": p.ask} for p in known],
            "overlay_actions": [{"id": name, "name": label} for name, label in OVERLAY_ACTIONS.items()],
            "apps": [{"id": app.id, "name": app.name} for app in apps],
            "keys": sorted(keycodes.CODES),
            "timing": {name: timing.get(name, getattr(defaults, name)) for name in TIMINGS},
            "lights": self._lights(),
            "back_routing": _back_routing(data),
        }

    def _read(self) -> tuple[str, dict[str, Any], str]:
        """The config file's text, its tables, and what is wrong with it if it cannot be used."""
        try:
            text = self.config_path.read_text()
        except FileNotFoundError:
            return "", {}, ""
        except (OSError, UnicodeDecodeError) as error:
            return "", {}, f"cannot read {self.config_path}: {error}"
        try:
            return text, tomllib.loads(text), ""
        except tomllib.TOMLDecodeError as error:
            return text, {}, f"{self.config_path}: invalid TOML: {error}"

    @staticmethod
    def _button(
        name: str,
        table: Mapping[str, Any],
        known: list[Preset],
        names: Mapping[str, str],
        volume: Mapping[str, None],
    ) -> dict[str, Any]:
        key = table["key"] if isinstance(table.get("key"), str) else ""
        locked = "navigation" if key in NAVIGATION_KEYS else ""
        when = table["when"] if isinstance(table.get("when"), list) else []
        index = _overlay_index(when)
        entry = when[index] if index is not None else {}

        def scope(scope_id: str, title: str, binding: Any) -> dict[str, Any]:
            binding = _table(binding)
            shown: dict[str, Any] = {"scope": scope_id, "title": title}
            for slot in SLOTS:
                shown[slot] = presets.describe(binding[slot], known, names) if slot in binding else None
            if locked:
                shown["tap"] = dict(_AS_NORMAL)
            return shown

        if "global" in table:
            mode, scopes = "global", [scope("global", "In every app", table["global"])]
        else:
            mode = "apps"
            scopes = [
                scope(f"app:{app}", names.get(app, app), binding)
                for app, binding in _table(table.get("apps")).items()
            ]
            scopes.append(scope("default", "In every other app", table.get("default")))
        return {
            "name": name,
            "key": key,
            "locked": locked,
            "role": "volume" if key in volume else "",
            "saved": True,
            "mode": mode,
            "scopes": scopes,
            # How many state-dependent actions the file sets for it; the app does not edit them.
            "when": len(when) - (index is not None),
            "overlay": {
                slot: {"id": name, "label": OVERLAY_ACTIONS[name]}
                if (name := _overlay_of(entry.get(slot)))
                else None
                for slot in OVERLAY_SLOTS
            },
        }

    def _lights(self) -> dict[str, Any]:
        try:
            stored = tomllib.loads(self.lights_path.read_text())
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            stored = {}
        return {key: stored.get(key, default) for key, default in LIGHTS_DEFAULTS.items()}

    # Changing

    def apply(self, command: Any) -> str:
        """Carry out one command. Returns "" or what is wrong, one problem per line; nothing is
        changed in that case."""
        if not isinstance(command, Mapping):
            return "command: must be an object"
        handler = getattr(self, f"_op_{command.get('op')}", None)
        if handler is None:
            return f"op: unknown command '{command.get('op')}'"
        try:
            if command["op"] == "set_lights":
                return self._set_lights(command.get("lights"))
            _, data, error = self._read()
            if error:
                return error
            if command["op"] == "set_timing":
                self._set_timing(command, data)
                return self._save(data)
            if command["op"] == "set_back_routing":
                _set_back_routing(command.get("enabled"), data)
                return self._save(data)
            if command["op"] == "set_overlay":
                self._set_overlay(command, data)
                return self._save(data)
            buttons = data["buttons"] = _table(data.get("buttons"))
            handler(command, buttons, _volume_keys(data))
            return self._save(data)
        except _Refused as error:
            return str(error)

    def _save(self, data: dict[str, Any]) -> str:
        text = MARKER + dumps(data, inline_depth=4)
        try:
            parse(text)
        except ConfigError as error:
            return "\n".join(error.errors)
        try:
            # The last file written by hand is worth keeping; the app's own earlier saves are not.
            old = self.config_path.read_text() if self.config_path.exists() else ""
            if old and not old.startswith(MARKER):
                shutil.copyfile(self.config_path, self.config_path.with_name(self.config_path.name + ".bak"))
            _replace(self.config_path, text)
        except OSError as error:
            return f"cannot write {self.config_path}: {error.strerror}"
        return self.reload()

    @staticmethod
    def _existing(buttons: dict[str, Any], name: str) -> dict[str, Any]:
        if not isinstance(buttons.get(name), Mapping):
            raise _Refused(f'there is no button called "{name}"')
        buttons[name] = table = dict(buttons[name])
        return table

    def _op_set_action(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        name, scope, slot = _field(command, "button"), _field(command, "scope"), _field(command, "slot")
        if not name.strip():
            raise _Refused("button: give the button a name")
        if slot not in SLOTS:
            raise _Refused('slot: must be "tap", "hold", "press", "release" or "double"')
        app = scope.removeprefix("app:")
        if scope not in ("global", "default") and (not scope.startswith("app:") or not app.strip()):
            raise _Refused('scope: must be "global", "default" or "app:" and an app ID')
        if "action" not in command:
            raise _Refused("action: is missing")
        action = self._action(command["action"])
        if isinstance(buttons.get(name), Mapping):
            table = self._existing(buttons, name)
        else:
            table = buttons[name] = {"key": self._new_key(command.get("key"), buttons)}
            if scope == "global":
                table["global"] = {}
        key = table.get("key")
        if "global" in table and scope != "global":
            raise _Refused(f'"{name}" does the same in every app; switch it to "different per app" first')
        if "global" not in table and scope == "global":
            raise _Refused(f'"{name}" is different per app; switch it to "same in every app" first')
        _navigation_allows(key, slot)

        if scope == "global":
            binding = table["global"] = _table(table.get("global"))
        elif scope == "default":
            binding = table["default"] = _table(table.get("default"))
        else:
            apps = table["apps"] = _table(table.get("apps"))
            binding = apps[app] = _table(apps.get(app))
        if action is None:
            binding.pop(slot, None)
        else:
            binding[slot] = action
        if "double" in binding:
            binding.pop("repeat", None)
        if "hold" in binding:
            binding.pop("repeat", None)
        elif action is not None and slot in WITH_HOLD:
            raise _Refused("this runs only with a hold: set what holding it does first")
        else:
            # Without its hold, what runs as the button goes down and is let go goes too.
            for other in WITH_HOLD:
                binding.pop(other, None)
        _tidy(buttons, name)

    def _action(self, wanted: Any) -> dict[str, Any] | None:
        if wanted is None:
            return None
        try:
            if isinstance(wanted, Mapping) and isinstance(wanted.get("preset"), str):
                for preset in presets.load(self.preset_paths):
                    if preset.id == wanted["preset"]:
                        value = wanted.get("value", "")
                        return presets.build(preset, value if isinstance(value, str) else "")
                raise _Refused(f"unknown ready-made action '{wanted['preset']}'")
            if isinstance(wanted, Mapping) and isinstance(wanted.get("custom"), str):
                text = wanted.get("text", "")
                return presets.custom(wanted["custom"], text if isinstance(text, str) else "")
        except _Refused:
            raise
        except ValueError as error:
            raise _Refused(str(error)) from None
        raise _Refused("action: must be a ready-made action, a custom one, or none")

    @staticmethod
    def _new_key(key: Any, buttons: Mapping[str, Any]) -> str:
        if not isinstance(key, str) or not key:
            raise _Refused("key: press the button on the remote first, so its key is known")
        if key not in keycodes.CODES:
            raise _Refused(f"key: unknown key '{key}'")
        for name, table in buttons.items():
            if isinstance(table, Mapping) and table.get("key") == key:
                raise _Refused(f'{key} is already the button "{name}"')
        return key

    def _op_set_mode(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        name, mode = _field(command, "button"), _field(command, "mode")
        table = self._existing(buttons, name)
        if mode == "apps":
            if "global" in table:
                table["default"] = table.pop("global")
        elif mode == "global":
            if "global" not in table:
                default = _table(table.get("default"))
                if not any(slot in default for slot in SLOTS):
                    raise _Refused('set what it does "in every other app" first; that becomes the one action')
                table.pop("apps", None)
                table["global"] = table.pop("default")
        else:
            raise _Refused('mode: must be "global" or "apps"')
        _tidy(buttons, name)

    def _op_rename(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        old, new = _field(command, "button"), _field(command, "name").strip()
        self._existing(buttons, old)
        if not new:
            raise _Refused("name: give the button a name")
        if new != old and new in buttons:
            raise _Refused(f'there is already a button called "{new}"')
        renamed = {(new if name == old else name): table for name, table in buttons.items()}
        buttons.clear()
        buttons.update(renamed)

    def _op_remove(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        name = _field(command, "button")
        self._existing(buttons, name)
        del buttons[name]

    def _op_remove_scope(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        name, scope = _field(command, "button"), _field(command, "scope")
        table = self._existing(buttons, name)
        if scope == "default":
            table.pop("default", None)
        elif scope.startswith("app:"):
            apps = table["apps"] = _table(table.get("apps"))
            apps.pop(scope.removeprefix("app:"), None)
        else:
            raise _Refused('scope: must be "default" or "app:" and an app ID')
        _tidy(buttons, name)

    def _op_reset(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        name = _field(command, "button")
        defaults = presets.default_buttons()
        if name not in defaults:
            raise _Refused(f'"{name}" has no default to go back to; remove it instead')
        buttons[name] = defaults[name]

    def _op_reset_all(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        buttons.clear()
        buttons.update(presets.default_buttons())

    def _op_set_lights(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        """Present so the command is known; `apply` handles it, as it does not touch the config."""

    def _op_set_overlay(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        """Present so the command is known; `apply` handles it, as it also changes [state]."""

    def _set_overlay(self, command: Mapping[str, Any], data: dict[str, Any]) -> None:
        """Set or take off the overlay action of one gesture of a button."""
        name, slot = _field(command, "button"), _field(command, "slot")
        if not name.strip():
            raise _Refused("button: give the button a name")
        if slot not in OVERLAY_SLOTS:
            raise _Refused('slot: must be "tap", "double" or "hold"')
        if "action" not in command:
            raise _Refused("action: is missing")
        wanted = command["action"]
        if wanted is not None and wanted not in OVERLAY_ACTIONS:
            raise _Refused('action: must be "dismiss", "expand" or none')
        buttons = data["buttons"] = _table(data.get("buttons"))
        if isinstance(buttons.get(name), Mapping):
            table = self._existing(buttons, name)
        elif wanted is None:
            return
        else:
            table = buttons[name] = {"key": self._new_key(command.get("key"), buttons)}
        if wanted is not None:
            _navigation_allows(table.get("key"), slot)
        when = list(table["when"]) if isinstance(table.get("when"), list) else []
        index = _overlay_index(when)
        if wanted is not None:
            for position, entry in enumerate(when):
                if position != index and _tests_passive(entry):
                    raise _Refused(
                        "config.toml already says what this button does while an overlay is on screen; "
                        "change it there"
                    )
            states = data["state"] = _table(data.get("state"))
            if OVERLAY_STATE not in states:
                states[OVERLAY_STATE] = dict(GLANCE_STATE)
            elif states[OVERLAY_STATE] != GLANCE_STATE:
                raise _Refused(
                    f"[state.{OVERLAY_STATE}] in config.toml reads something other than Glance's State; "
                    "rename that table in the file first"
                )
        if index is None:
            if wanted is None:
                return
            # After the entries written by hand, so each of them keeps its meaning.
            when.append(dict(_OVERLAY_TEST))
            index = len(when) - 1
        entry = when[index] = dict(when[index])
        if wanted is None:
            entry.pop(slot, None)
        else:
            entry[slot] = overlay_action(wanted)
        if not any(slot in entry for slot in OVERLAY_SLOTS):
            del when[index]
        if when:
            table["when"] = when
        else:
            table.pop("when", None)
        _tidy(buttons, name)

    def _op_set_timing(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        """Present so the command is known; `apply` handles it, as it is not about a button."""

    def _op_set_back_routing(
        self, command: Mapping[str, Any], buttons: dict[str, Any], volume: Mapping[str, None]
    ) -> None:
        """Present so the command is known; `apply` handles it, as it changes states too."""

    @staticmethod
    def _set_timing(command: Mapping[str, Any], data: dict[str, Any]) -> None:
        name, value = command.get("name"), command.get("value")
        if name not in TIMINGS:
            raise _Refused("name: must be one of " + ", ".join(TIMINGS))
        if isinstance(value, bool) or not isinstance(value, int):
            raise _Refused(f"{name}: must be a whole number of milliseconds")
        if value <= 0:
            raise _Refused(f"{name}: must be greater than 0")
        data["timing"] = {**_table(data.get("timing")), name: value}

    def _set_lights(self, wanted: Any) -> str:
        if not isinstance(wanted, Mapping):
            return "lights: must be an object"
        new: dict[str, Any] = {}
        for key in ("hyperhdr", "ledfx"):
            if not isinstance(wanted.get(key), str):
                return f"{key}: must be an address"
            new[key] = wanted[key].strip()
        hosts = wanted.get("wled")
        if not isinstance(hosts, list) or not all(isinstance(host, str) for host in hosts):
            return "wled: must be a list of addresses"
        new["wled"] = [host.strip() for host in hosts if host.strip()]
        gap = wanted.get("switch_gap_s")
        if isinstance(gap, bool) or not isinstance(gap, int | float) or gap < 0:
            return "switch_gap_s: must be a number of seconds, 0 or more"
        new["switch_gap_s"] = gap
        try:
            stored = tomllib.loads(self.lights_path.read_text())
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            stored = {}
        try:
            _replace(self.lights_path, dumps({**stored, **new}))
        except (OSError, TypeError) as error:
            return f"cannot write {self.lights_path}: {error}"
        return ""


def _back_button(buttons: Mapping[str, Any]) -> str | None:
    """The name of the button on Back, if the file has one."""
    for name, table in buttons.items():
        if isinstance(table, Mapping) and table.get("key") == back.KEY:
            return name
    return None


def _back_problem(data: Mapping[str, Any]) -> str:
    """Why the switch cannot tell what of Back's routing is its own; "" when it can."""
    states = _table(data.get("state"))
    for name, wanted in back.STATES.items():
        if name in states and states[name] != wanted:
            owner = wanted["service"].rsplit(".", 1)[-1]
            return (
                f"[state.{name}] in config.toml is not {owner}'s {wanted['property']}; rename it there first"
            )
    name = _back_button(_table(data.get("buttons")))
    when = _table(data["buttons"][name]).get("when", []) if name is not None else []
    if not isinstance(when, list):
        return "Back's when list in config.toml is not a list; fix it there first"
    for entry in when:
        tested = entry.get("state") if isinstance(entry, Mapping) else None
        # The overlay actions' own entry (passive only) leaves the routing's entries alone: they
        # come first, and it after them.
        if tested in back.TESTED and entry not in back.ENTRIES and not _is_overlay_entry(entry):
            return f"Back already has its own entry for {tested} in config.toml; change it there"
    ours = [entry for entry in when if entry in back.ENTRIES]
    if ours and when[: len(back.ENTRIES)] != back.ENTRIES:
        return "Back's entries in config.toml were changed by hand; change them there"
    return ""


def _back_routing(data: Mapping[str, Any]) -> dict[str, Any]:
    """Whether Back's routing (README, "Back") is on, and what keeps the switch from working."""
    problem = _back_problem(data)
    name = _back_button(_table(data.get("buttons")))
    when = _table(data["buttons"][name]).get("when") if name is not None else None
    on = not problem and isinstance(when, list) and when[: len(back.ENTRIES)] == back.ENTRIES
    return {"enabled": on, "problem": problem}


def _set_back_routing(enabled: Any, data: dict[str, Any]) -> None:
    """Write or remove exactly Back's routing: its `when` entries, at the front of Back's list,
    and the `[state.NAME]` tables they need. Nothing else in the file changes."""
    if not isinstance(enabled, bool):
        raise _Refused("enabled: must be true or false")
    problem = _back_problem(data)
    if problem:
        raise _Refused(problem)
    if _back_routing(data)["enabled"] == enabled:
        return
    buttons = data["buttons"] = _table(data.get("buttons"))
    states = data["state"] = _table(data.get("state"))
    name = _back_button(buttons)
    if enabled:
        for state, table in back.STATES.items():
            states.setdefault(state, dict(table))
        if name is None:
            name = next(n for n in ("back", "Back button", "Back key") if n not in buttons)
            buttons[name] = {"key": back.KEY}
        table = buttons[name] = dict(buttons[name])
        table["when"] = [*back.ENTRIES, *table.get("when", [])]
        return
    table = buttons[name] = dict(buttons[name])
    rest = table.pop("when")[len(back.ENTRIES) :]
    if rest:
        table["when"] = rest
    elif not any(scope in table for scope in ("global", "apps", "default")):
        del buttons[name]
    used = {
        entry.get("state")
        for other in buttons.values()
        if isinstance(other, Mapping) and isinstance(other.get("when"), list)
        for entry in other["when"]
        if isinstance(entry, Mapping)
    }
    for state in back.STATES:
        if state not in used:
            states.pop(state, None)
    if not states:
        del data["state"]


def _navigation_allows(key: Any, slot: str) -> None:
    """Refuses what a key that moves around the screen cannot have."""
    if key in NAVIGATION_KEYS and slot == "tap":
        raise _Refused("the plain press of this button cannot be changed; set what holding it does")
    if key in NAVIGATION_KEYS and slot == "double":
        # Its single press would have to wait to see whether a second one comes.
        raise _Refused("this button moves around the screen and cannot wait for a second press")


def _tests_passive(entry: Any) -> bool:
    """Whether a `when` entry holds while Glance shows a passive overlay."""
    if not isinstance(entry, Mapping) or entry.get("state") != OVERLAY_STATE:
        return False
    listed = entry.get("in")
    return entry.get("equals") == "passive" or (isinstance(listed, list) and "passive" in listed)


def _volume_keys(data: Mapping[str, Any]) -> dict[str, None]:
    """The key names of volume up, down and mute, in that order."""
    volume = _table(data.get("volume"))
    keys = {}
    for setting, _ in _VOLUME:
        key = volume.get(setting)
        keys[key if isinstance(key, str) else keycodes.name(getattr(VolumeKeys(), setting))] = None
    return keys


def _tidy(buttons: dict[str, Any], name: str) -> None:
    """Drop what a change left empty, keep a navigation key's plain press, and remove the button
    when it no longer does anything of its own. The `when` list of a button is set in the file:
    it is never changed here, and a button that has one is never removed for being empty."""
    table = buttons[name]
    conditional = "when" in table
    key = table.get("key")
    passes = {"keys": [key]}
    navigation = key in NAVIGATION_KEYS

    def empty(binding: Any) -> bool:
        binding = _table(binding)
        return "hold" not in binding and "double" not in binding and (navigation or "tap" not in binding)

    if "global" in table:
        if empty(table["global"]):
            if conditional:
                del table["global"]
            else:
                del buttons[name]
        elif navigation:
            table["global"] = {**table["global"], "tap": passes}
        return
    apps = {app: binding for app, binding in _table(table.get("apps")).items() if not empty(binding)}
    if navigation:
        apps = {app: {**binding, "tap": passes} for app, binding in apps.items()}
    if apps:
        table["apps"] = apps
    else:
        table.pop("apps", None)
    if empty(table.get("default")):
        table.pop("default", None)
        if not apps:
            if not conditional:
                del buttons[name]
        elif navigation:
            table["default"] = {"tap": passes, "repeat": True}
    elif navigation:
        table["default"] = {**table["default"], "tap": passes}


def _replace(path: Path, text: str) -> None:
    """Write `text` to `path` so that a reader sees the old file or the new one, never a part."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(text)
        os.replace(temporary, path)
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise
