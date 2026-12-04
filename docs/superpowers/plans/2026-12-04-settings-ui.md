# Settings app implementation plan

**Goal:** a 10-foot QML app on the TV that edits the remote's buttons through the daemon.

**Architecture:** the daemon gains a `Settings` service (pure Python, file I/O injected by path)
exposed as three D-Bus methods on a second interface. The QML app holds no rules: it fetches one
JSON state, draws it, and sends one JSON command per change.

**Tech stack:** Python 3.12 standard library, dbus-next; QML with `org.kde.bigscreen`, Kirigami
and `org.kde.plasma.workspace.dbus`, run by `qml6`.

**Spec:** `docs/superpowers/specs/2026-12-04-settings-ui-design.md`

## Global constraints

- Everything in `AGENTS.md` "Rules". No new runtime dependency. Test first, 100% line coverage.
- The app never touches files. A saved config is validated with `config.parse` before it
  replaces the old file; the old file is kept as `config.toml.bak`.
- The tap action of a navigation key cannot be changed; volume keys cannot be bound.

## Rulings made while planning

- One state call and one command call instead of the spec's eight methods: `GetState() -> s`,
  `Apply(s) -> s`, `CaptureKey(d) -> s` on `org.bigscreen.Remote.Settings`. Same abilities,
  less QML. Cost if wrong: other D-Bus clients get a coarser interface.
- `CaptureKey` ends on timeout only (capped at 30 s), not when the caller leaves the bus.
- "Do nothing" needs an action that does nothing: a new action kind `{ nothing = true }`.
- A button whose last action is cleared is removed from the config (it is a plain key again).
- A navigation key gets its pass-through written by the daemon: `tap = { keys = [itself] }`, and
  in per-app mode `default = { tap = { keys = [itself] }, repeat = true }`.
- Navigation keys: `KEY_UP KEY_DOWN KEY_LEFT KEY_RIGHT KEY_ENTER KEY_KPENTER KEY_SELECT KEY_OK
  KEY_BACK KEY_ESC`. They are not listed until added with "Add a button".
- A file written by the app starts with a marker comment; `comments_at_risk` is true when the
  current file lacks it, and the app asks once before the first save.
- "Open an app" runs `gtk-launch <desktop id>` (present on the TV).

## JSON

State:

```
{"comments_at_risk": bool, "active_app": str,
 "buttons": [{"name", "key", "locked": ""|"navigation"|"volume", "mode": "global"|"apps",
              "scopes": [{"scope": "global"|"default"|"app:<id>", "title": str,
                          "tap": ACTION|null, "hold": ACTION|null}]}],
 "presets": [{"id", "name", "group", "ask": ""|"app"|"key"|"text"}],
 "apps": [{"id", "name"}], "keys": [str],
 "lights": {"hyperhdr": str, "ledfx": str, "wled": [str], "switch_gap_s": number}}
ACTION = {"label": str, "preset": id|"", "value": str, "custom": ""|"keys"|"command"|"cec", "text": str}
```

Commands (`Apply`), each returning `""` or the problems, one per line:

```
{"op": "set_action", "button", "key", "scope", "slot": "tap"|"hold",
 "action": null | {"preset": id, "value": str} | {"custom": kind, "text": str}}
{"op": "set_mode", "button", "mode"}        {"op": "rename", "button", "name"}
{"op": "remove", "button"}                  {"op": "remove_scope", "button", "scope"}
{"op": "reset", "button"}                   {"op": "reset_all"}
{"op": "set_lights", "lights": {...}}
```

## Tasks

1. **`nothing` action.** `actions.py`: `NothingSpec`, registered as `nothing` (value must be
   `true`). Tests in `tests/unit/test_actions.py`.
2. **TOML writer.** `tomlwriter.py`: `dumps(data: Mapping) -> str` for str, bool, int, float,
   lists, and tables (nested tables as headers, tables inside lists inline, keys quoted when
   needed). Raises `TypeError` on anything else. Tests: round trip through `tomllib` for the
   example config and edge cases.
3. **Presets.** `presets.py` and package data `data/presets.toml`, `data/defaults.toml`:
   `load(paths) -> list[Preset]` (later files add or replace by id; a bad user file is logged and
   skipped), `build(preset, value) -> action table`, `describe(action, presets, app_names) ->
   ACTION`, `custom(kind, text) -> action table`. `defaults.toml` holds the shipped buttons and
   must equal the example config's (a test checks).
4. **Installed apps.** `apps.py`: `installed(dirs) -> list[App]` from `applications/*.desktop`
   (Type=Application, not Hidden/NoDisplay, first wins by id, sorted by name);
   `data_dirs(environ)`.
5. **Settings service.** `settings.py`: `Settings(config_path, lights_path, presets_paths,
   app_dirs, reload, active_app)` with `state() -> dict` and `apply(command: dict) -> str`.
   Atomic write, backup, marker, validation, reload.
6. **Key capture.** `Router.capture(callback)` / `cancel_capture()`: the next press is swallowed
   and its key name passed to the callback, before the wake gate.
7. **D-Bus.** `SettingsInterface` in `adapters/dbus_api.py`, exported on the same path by
   `serve`; wired in `daemon.py`.
8. **The app.** `ui/Main.qml` and pages; `install.sh` copies `ui/` and writes the desktop file;
   `uninstall.sh` removes them. Checked on the TV with an offscreen render.
9. **Docs.** README, AGENTS.md layout, verification notes.

## Review focus

- A hand-edited config with an action list (`tap = [a, b]`) must survive an unrelated edit.
- An app ID containing dots or spaces must round-trip as a quoted TOML key.
- `Apply` with malformed JSON or a missing field returns a message, never raises.
- A failed write (read-only folder) leaves the old file untouched and reports it.
- Capture must not leave a key stuck: the captured key's release is swallowed too.
