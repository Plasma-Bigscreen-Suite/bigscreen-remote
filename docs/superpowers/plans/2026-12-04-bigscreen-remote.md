# Bigscreen Remote Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A user-level daemon on the Plasma Bigscreen TV PC that grabs the air remote, passes keys
through, sends volume over CEC, runs programmable buttons, wakes the TV on any press, and owns the
CEC adapter.

**Architecture:** One asyncio process. A pure `Router` state machine and a pure `Tv` model hold
all behaviour and talk only to `Protocol` ports; thin adapters wrap python-evdev, a `cec-client`
child process and dbus-next. Everything except the adapters' wrapped libraries runs on macOS.

**Tech Stack:** Python 3.12+, setuptools, python-evdev (Linux only), dbus-next 0.2.3, `tomllib`,
pytest + pytest-asyncio + pytest-cov, ruff, `shreyasajj/ci` workflows.

**Spec:** `docs/superpowers/specs/2026-12-04-bigscreen-remote-design.md`

## Global Constraints

- Python `>=3.12`; the TV runs 3.12.3. No syntax or stdlib newer than 3.12.
- Runtime dependencies: `evdev>=1.7; sys_platform == "linux"` and `dbus-next==0.2.3`. Nothing else.
- `import evdev` appears only in `src/bigscreen_remote/adapters/evdev_io.py`, inside functions.
- ruff: line length 110, rules `E F W I B UP SIM RUF ASYNC`; `ruff format --check` must pass.
- 100% line coverage of `src/bigscreen_remote`, combined over `tests/unit` and `tests/component`.
  No `# pragma: no cover` except on `if __name__ == "__main__":`.
- Every test passes on macOS and on Linux without hardware, a D-Bus session or `/dev/uinput`.
- Test first: each behaviour has a failing test before its code.
- Conventional commits (`feat:`, `fix:`, `docs:`, `test:`, `ci:`, `chore:`). Never mention Claude,
  Claude Code or Anthropic in commits, PRs, code or docs; no `Co-Authored-By` or "Generated with".
- Third-party GitHub Actions are pinned to a full commit SHA; `shreyasajj/ci` is used at `@latest`.
- No root at runtime. No script runs `sudo`.
- No network listener. D-Bus name `org.bigscreen.Remote`, path `/org/bigscreen/Remote`.
- Defaults (spec): `hold_ms=600`, `ramp_delay_ms=400`, `ramp_period_ms=300`, `poll_s=30`,
  state stale after 3 polls, `wake_timeout_s=15`, wake re-assert at 2 s and 6 s, resume reclaim
  gaps `2,4,8,16,32,64` s, command timeout 10 s, rescan every 2 s, config mtime poll every 2 s,
  CEC restart backoff 1 s doubling to 30 s, ping silence limit 60 s.
- Device: vendor `0x1915`, product `0x1025`.
- Work happens on branch `feat/daemon`, merged to `main` by pull request once
  `report / CI passed` is green.

## Review Focus

1. **Key held across a state change.** A key is down when the config reloads, the receiver is
   unplugged, the PC suspends or the daemon stops: its release must still reach the sink exactly
   once, and a swallowed press must never leak a lone release. (Tasks 6, 11, 14)
2. **`cec-client` output the parser has not seen.** Garbled, partial or non-traffic lines, and a
   child that exits mid-line: ignored and logged, never an exception out of the read loop.
   (Task 9)
3. **Stale TV state.** CEC down or no reply for 3 polls while the TV was last seen in standby:
   the state must become `unknown` and presses must pass through, not be swallowed forever.
   (Tasks 10, 11)
4. **Config edited by hand, badly.** Empty file, wrong types, unknown key names, a half-saved file
   seen mid-write by the mtime poll: every error listed with its path, the running config kept.
   (Tasks 5, 14)
5. **Two keys held at once and fast re-press.** Volume up held while a programmable button is
   tapped; a button re-pressed before its hold timer or its command finished: each key keeps its
   own decision and timers. (Tasks 7, 8)

## File Structure

```
pyproject.toml  README.md  AGENTS.md  install.sh  uninstall.sh  .gitignore
.github/workflows/{ci,automerge,codeql-fix-prs}.yml   .github/dependabot.yml
config/config.example.toml        shipped default config
systemd/bigscreen-remote.service  udev/70-bigscreen-remote.rules
contrib/lights/lights.py          house-specific lights script (not in coverage)
scripts/{capture-cec.sh,smoke-tv.sh}
src/bigscreen_remote/
  __init__.py  __main__.py
  keycodes.py        name <-> code table
  ports.py           Protocols and small shared types
  actions.py         action specs, parser registry, ActionRunner
  config.py          TOML -> frozen dataclasses, validation
  router.py          key decision state machine
  cec/{__init__,frames,client,tv}.py
  adapters/{__init__,evdev_io,kwin,dbus_api,sleep}.py
  kwin/active-app.js
  daemon.py  cli.py
tests/
  fakes.py           FakeClock, FakeSink, FakeTv, FakeApps, FakeRunner, FakeBus
  fixtures/cec/*.txt captured cec-client transcripts
  fixtures/fake_cec_client.py
  unit/test_{keycodes,frames,actions,config,router_passthrough,router_volume,router_buttons,router_wake,tv}.py
  component/test_{cec_client,evdev_io,kwin,dbus_api,sleep,daemon,cli,install}.py
```

---

### Task 1: Project scaffold, CI and AGENTS.md

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `README.md`, `AGENTS.md`,
  `src/bigscreen_remote/__init__.py`, `tests/unit/test_package.py`,
  `.github/workflows/ci.yml`, `.github/workflows/automerge.yml`,
  `.github/workflows/codeql-fix-prs.yml`, `.github/dependabot.yml`

**Interfaces:**
- Produces: `bigscreen_remote.__version__: str`; console script `bigscreen-remote =
  bigscreen_remote.cli:main` (declared now, module arrives in Task 14); extra `test` =
  `pytest>=8`, `pytest-asyncio>=0.24`, `pytest-cov>=6`, `ruff==0.17.6`.

- [ ] **Step 1:** `git switch -c feat/daemon`.
- [ ] **Step 2: Failing test** `tests/unit/test_package.py`:

```python
def test_version_is_a_string():
    import bigscreen_remote
    assert isinstance(bigscreen_remote.__version__, str)
```

- [ ] **Step 3:** Run `python -m pytest tests/unit -q`. Expected: FAIL, `ModuleNotFoundError`.
- [ ] **Step 4:** Write `pyproject.toml`: setuptools `>=68`, static `version = "0.1.0"` under
  `[project]`, `[tool.setuptools.packages.find] where = ["src"]`, package data
  `bigscreen_remote = ["kwin/*.js"]`, pytest `asyncio_mode = "auto"`, `testpaths = ["tests"]`,
  `pythonpath = ["."]`, coverage `source = ["src/bigscreen_remote"]`, ruff as in Global
  Constraints. `__version__` read with `importlib.metadata.version("bigscreen-remote")`.
  Create a venv with Python 3.12+ and `pip install -e ".[test]"`.
- [ ] **Step 5:** Run `python -m pytest tests/unit -q && ruff check . && ruff format --check .`.
  Expected: 1 passed, no lint findings.
- [ ] **Step 6:** Copy from `shreyasajj/ci` `templates/`: `callers/python-app.yml` →
  `ci.yml` with `python-version: "3.12"`, `install: pip install -e ".[test]"`,
  `source: src/bigscreen_remote`, `unit: tests/unit`, `component: tests/component` (remove
  `integration`), `gates: combined=100`, `initial-version: "0.1.0"`; `callers/automerge.yml`;
  `callers/codeql-fix-prs.yml`; `dependabot/python.yml` → `.github/dependabot.yml`. Add an empty
  `tests/component/test_placeholder.py` with one passing test so the component level has results
  (deleted in Task 9).
- [ ] **Step 7:** Write `AGENTS.md` with these sections:
  - **Rules:** the four lines of `shreyasajj/ci` `templates/AGENTS-rules.md` verbatim, plus the
    Global Constraints above.
  - **Layout and commands:** the File Structure tree; `pip install -e ".[test]"`,
    `python -m pytest`, `ruff check .`, `ruff format .`.
  - **Changes needed outside this repository** (a checklist, each unchecked):
    - TV, needs sudo: `systemctl disable --now cec-remote.service cec.service`; remove
      `/etc/systemd/system/cec-remote.service`, `/etc/systemd/system/cec.service`,
      `/usr/local/bin/cec-remote.py`, `/usr/lib/systemd/system-sleep/cec-tv`, `/run/cec.fifo`.
    - TV, user: stop and disable `remote-lights.service`; remove `~/.local/bin/remote-lights.py`.
    - TV, user: Bigscreen `cecEnabled` off (done by `install.sh`).
    - `bigscreen-bridge`: optional adapter that forwards CEC power/source/volume to
      `org.bigscreen.Remote` when the name is on the session bus; update
      `docs/phase-power-priority-plan.md`, which says Home Assistant owns CEC.
    - `ha-bigscreen-bridge`: expose TV power, active source and volume buttons from that adapter;
      remove any reliance on a separate HA CEC integration for this TV.
    - GitHub: run `shreyasajj/ci` `scripts/setup_repo.py shreyasajj/bigscreen-remote` (needs
      `CI_APP_ID` and `CI_APP_PRIVATE_KEY_FILE` in the environment).
  - **Open items:** the second spare button's key name (find with `bigscreen-remote keys`).
- [ ] **Step 8:** Commit (`chore: scaffold project, CI and AGENTS.md`), push, open a pull request.
  Run `setup_repo.py shreyasajj/bigscreen-remote` without `--apply` and show the owner the
  output; apply only when they confirm. Expected: `report / CI passed` green on the PR.

### Task 2: Key code table

**Files:** Create `src/bigscreen_remote/keycodes.py`; Test `tests/unit/test_keycodes.py`

**Interfaces:**
- Produces: `code(name: str) -> int` (raises `KeyError`), `name(code: int) -> str` (returns
  `f"0x{code:x}"` for a code with no name), `CODES: dict[str, int]`, `EV_SYN=0, EV_KEY=1, EV_REL=2, EV_MSC=4`.

- [ ] **Step 1: Failing tests:**

```python
def test_known_codes():
    assert keycodes.code("KEY_ENTER") == 28
    assert keycodes.code("KEY_UP") == 103
    assert keycodes.code("KEY_COMPOSE") == 127
    assert keycodes.code("KEY_VOLUMEUP") == 115
    assert keycodes.code("KEY_POWER") == 116
    assert keycodes.code("BTN_LEFT") == 0x110
def test_round_trip_every_name():
    assert all(keycodes.code(keycodes.name(c)) == c for c in keycodes.CODES.values())
def test_unknown_name_raises(): ...      # pytest.raises(KeyError)
def test_unknown_code_is_hex():
    assert keycodes.name(0x2FF) == "0x2ff"
```

- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3:** Implement. `CODES: dict[str, int]` is generated once from
  `linux/input-event-codes.h` (all `KEY_*` and `BTN_*` with a numeric value; skip aliases that
  point at another name, and `KEY_MAX`, `KEY_CNT`, `KEY_RESERVED`) and committed as a literal.
- [ ] **Step 4:** Run; expect PASS. Commit `feat: add key code table`.

### Task 3: CEC frames

**Files:** Create `src/bigscreen_remote/cec/__init__.py`, `cec/frames.py`; Test
`tests/unit/test_frames.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) Frame(initiator: int, destination: int, opcode: int | None, params: bytes = b"")`
  - `Frame.parse(text: str) -> Frame` (raises `FrameError(ValueError)`), `Frame.encode() -> str`
    (lower-case hex, colon separated), `Frame.broadcast -> bool`
  - `class Opcode(IntEnum)`: `FEATURE_ABORT=0x00, IMAGE_VIEW_ON=0x04, STANDBY=0x36,
    USER_CONTROL_PRESSED=0x44, USER_CONTROL_RELEASED=0x45, ROUTING_CHANGE=0x80,
    ACTIVE_SOURCE=0x82, REQUEST_ACTIVE_SOURCE=0x85, SET_STREAM_PATH=0x86,
    GIVE_POWER_STATUS=0x8F, REPORT_POWER_STATUS=0x90`
  - `class UserControl(IntEnum)`: `SELECT=0x00, UP=0x01, DOWN=0x02, LEFT=0x03, RIGHT=0x04,
    ROOT_MENU=0x09, EXIT=0x0D, VOLUME_UP=0x41, VOLUME_DOWN=0x42, MUTE=0x43`
  - `TV=0, AUDIO=5, BROADCAST=15`

- [ ] **Step 1: Failing tests:**

```python
def test_parse_active_source():
    f = Frame.parse("1f:82:10:00")
    assert (f.initiator, f.destination, f.opcode, f.params) == (1, 15, 0x82, b"\x10\x00")
    assert f.broadcast
def test_parse_poll_has_no_opcode():
    assert Frame.parse("10").opcode is None
def test_encode_round_trip():
    assert Frame.parse("01:90:01").encode() == "01:90:01"
@pytest.mark.parametrize("bad", ["", "zz", "1f:8", "1f:82:1g", "1f::82", "1ff:82", ":".join(["00"] * 17)])
def test_parse_rejects(bad):
    with pytest.raises(FrameError): Frame.parse(bad)
def test_parse_accepts_upper_case_and_spaces():
    assert Frame.parse(" 1F:82:10:00 ").opcode == 0x82
```

- [ ] **Step 2:** Run; FAIL. **Step 3:** Implement (max 16 bytes per frame). **Step 4:** PASS.
  Commit `feat: add CEC frame codec`.

### Task 4: Ports, fakes and actions

**Files:** Create `src/bigscreen_remote/ports.py`, `src/bigscreen_remote/actions.py`,
`tests/fakes.py`; Test `tests/unit/test_actions.py`

**Interfaces:**
- Produces in `ports.py`:
  - `@dataclass(frozen=True) InputEvent(device: str, type: int, code: int, value: int)`
  - `class Handle(Protocol): def cancel(self) -> None`
  - `class Clock(Protocol): def now(self) -> float; def call_later(self, delay: float, fn: Callable[[], None]) -> Handle`
  - `class KeySink(Protocol): def write(self, event: InputEvent) -> None; def press(self, code: int) -> None; def release(self, code: int) -> None`
    (`write` goes to the clone of `event.device`; `press`/`release` go to the action keyboard and
    include the sync)
  - `class AppTracker(Protocol): active_app: str | None`
  - `class CecBus(Protocol): connected: bool; def send(self, command: str) -> None`
  - `class CommandRunner(Protocol): def start(self, argv: Sequence[str], timeout_s: float) -> bool`
    (False if refused)
  - `class TvPort(Protocol): def gate(self) -> bool; def volume(self, step: VolumeStep) -> None; def send(self, command: str) -> None`
  - `class VolumeStep(Enum): UP, DOWN, MUTE`
- Produces in `actions.py`:
  - `KeysSpec(codes: tuple[int, ...])`, `CommandSpec(argv: tuple[str, ...], timeout_s: float = 10.0)`,
    `CecSpec(command: str)`; `ActionSpec = KeysSpec | CommandSpec | CecSpec`
  - `parse_action(table: Mapping[str, object], path: str) -> ActionSpec` (raises
    `ActionError(ValueError)` whose message starts with `path`)
  - `register(key: str, parser, runner)` — the extension point; the three built-ins use it
  - `class ActionRunner: def __init__(self, *, sink: KeySink, tv: TvPort, commands: CommandRunner); def run(self, spec: ActionSpec, *, owner: str) -> None`
  - `CEC_NAMED = {"on", "standby", "as", "volup", "voldown", "mute"}`
- Produces in `tests/fakes.py`: `FakeClock` (`advance(seconds)` fires due callbacks in time
  order), `FakeSink` (`.events: list`), `FakeTv` (`.gate_result`, `.volumes`, `.sent`),
  `FakeApps`, `FakeRunner` (`.started`, `.busy`), `FakeBus` (`.sent`, `.connected`).

- [ ] **Step 1: Failing tests:**

```python
def test_parse_keys(): assert parse_action({"keys": ["KEY_LEFTCTRL", "KEY_F"]}, "p") == KeysSpec((29, 33))
def test_parse_command(): assert parse_action({"command": ["lights", "off"]}, "p") == CommandSpec(("lights", "off"))
def test_parse_command_timeout(): assert parse_action({"command": ["x"], "timeout_s": 3}, "p").timeout_s == 3.0
def test_parse_cec_named(): assert parse_action({"cec": "volup"}, "p") == CecSpec("volup")
def test_parse_cec_raw_is_normalised(): assert parse_action({"cec": "tx 15:44:41"}, "p") == CecSpec("tx 15:44:41")
@pytest.mark.parametrize("table,needle", [
    ({}, "needs one of"), ({"keys": ["KEY_A"], "cec": "as"}, "only one of"),
    ({"keys": []}, "at least one key"), ({"keys": ["KEY_NOPE"]}, "unknown key 'KEY_NOPE'"),
    ({"command": "ls -l"}, "list of strings"), ({"command": []}, "at least one"),
    ({"cec": "tx zz"}, "invalid CEC frame"), ({"cec": "reboot"}, "unknown CEC command"),
    ({"bogus": 1}, "unknown action 'bogus'"), ({"command": ["x"], "timeout_s": 0}, "timeout_s"),
])
def test_parse_errors_name_the_path(table, needle):
    with pytest.raises(ActionError, match=r"^buttons\.a\.tap: ") as e: parse_action(table, "buttons.a.tap")
    assert needle in str(e.value)
def test_run_keys_presses_in_order_and_releases_in_reverse():
    # sink.events == [("press",29),("press",33),("release",33),("release",29)]
def test_run_command_starts_runner(): ...
def test_run_command_refused_is_logged_not_raised(caplog): ...   # FakeRunner.busy = True
def test_run_cec_sends_to_tv(): ...
def test_runner_exception_is_logged_not_raised(caplog): ...
def test_register_adds_a_new_action_type(): ...   # register("noop", ...) then parse and run it
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. Commit
  `feat: add ports, test fakes and actions`.

### Task 5: Config

**Files:** Create `src/bigscreen_remote/config.py`, `config/config.example.toml`; Test
`tests/unit/test_config.py`

**Interfaces:**
- Consumes: `keycodes.code`, `actions.parse_action`, `UserControl`.
- Produces: `parse(text: str) -> Config`, `load(path: Path) -> Config`,
  `ConfigError(Exception)` with `.errors: list[str]` and `str()` = errors joined by newline.
  Frozen dataclasses:
  - `Config(device, timing, cec, volume, wake, sleep, buttons: Mapping[int, Button])` (keyed by
    key code)
  - `DeviceConfig(vendor: int = 0x1915, product: int = 0x1025)`
  - `Timing(hold_ms: int = 600, ramp_delay_ms: int = 400, ramp_period_ms: int = 300)`
  - `CecConfig(client: str = "cec-client", osd_name: str = "Bigscreen", volume_target: str = "auto", poll_s: float = 30.0, navigation_enabled: bool = True, navigation: Mapping[int, int])`
    (user-control code → key code; default `UP→KEY_UP, DOWN→KEY_DOWN, LEFT→KEY_LEFT,
    RIGHT→KEY_RIGHT, SELECT→KEY_ENTER, EXIT→KEY_BACK, ROOT_MENU→KEY_HOMEPAGE`)
  - `VolumeKeys(up: int, down: int, mute: int)` defaults `KEY_VOLUMEUP/DOWN`, `KEY_MUTE`
  - `WakeConfig(enabled: bool = True, timeout_s: float = 15.0, reassert_s: tuple[float, ...] = (2.0, 6.0))`
  - `SleepConfig(standby_tv_on_suspend: bool = True, resume_commands: tuple[tuple[str, ...], ...] = (), reclaim_gaps_s: tuple[float, ...] = (2, 4, 8, 16, 32, 64))`
  - `Button(name: str, key: int, global_: Binding | None, apps: Mapping[str, Binding], default: Binding | None)`
  - `Binding(tap: tuple[ActionSpec, ...] = (), hold: tuple[ActionSpec, ...] = (), repeat: bool = False)`
    (`tap`/`hold` accept one action table or a list of them)

- [ ] **Step 1: Failing tests** (each asserts on `ConfigError.errors`):

```python
def test_empty_text_gives_defaults():
    c = parse(""); assert c.timing.hold_ms == 600 and c.cec.volume_target == "auto" and c.buttons == {}
def test_example_config_loads():
    c = load(Path("config/config.example.toml")); assert keycodes.code("KEY_COMPOSE") in c.buttons
def test_global_and_apps_is_rejected():
    # errors == ['buttons.star: has a global binding, so it cannot also have per-app bindings '
    #            '(remove "global" or remove "apps"/"default")']
def test_global_and_default_is_rejected(): ...   # same message
def test_local_button_with_default_and_apps(): ...
def test_tap_accepts_a_list_of_actions(): ...
def test_all_errors_are_reported_together():   # 3 distinct mistakes -> len(errors) == 3
@pytest.mark.parametrize("text,needle", [
    ("[timing]\nhold_ms = -1", "timing.hold_ms: must be greater than 0"),
    ("[timing]\nhold_ms = 'x'", "timing.hold_ms: must be an integer"),
    ("[timing]\nbogus = 1", "timing.bogus: unknown setting"),
    ("[nope]\n", "nope: unknown section"),
    ("[cec]\nvolume_target = 'amp'", 'cec.volume_target: must be one of "tv", "audio", "auto"'),
    ("[buttons.a]\n", "buttons.a.key: is required"),
    ("[buttons.a]\nkey='KEY_NOPE'\nglobal={tap={cec='as'}}", "buttons.a.key: unknown key 'KEY_NOPE'"),
    ("[buttons.a]\nkey='KEY_F5'", "buttons.a: needs a global binding or per-app bindings"),
    ("[buttons.a]\nkey='KEY_F5'\nglobal={}", "buttons.a.global: needs tap, hold or double"),
    ("[buttons.a]\nkey='KEY_F5'\nglobal={hold={cec='as'},repeat=true}", "buttons.a.global.repeat: only allowed with tap alone"),
    ("[buttons.a]\nkey='KEY_VOLUMEUP'\nglobal={tap={cec='as'}}", "buttons.a.key: KEY_VOLUMEUP is a volume key"),
    ("[cec.navigation]\nkeys = { warp = 'KEY_UP' }", "cec.navigation.keys.warp: unknown CEC button"),
    ("[device]\nvendor = 70000", "device.vendor: must be between 0 and 65535"),
    ("[wake]\nreassert_s = [2, 'x']", "wake.reassert_s"),
])
def test_validation_errors(text, needle): ...
def test_two_buttons_on_one_key():   # 'buttons.b.key: KEY_F5 is already used by buttons.a'
def test_invalid_toml_reports_line():  # errors[0] startswith 'config: invalid TOML'
def test_load_missing_file():          # errors == ['config: cannot read <path>: ...']
def test_action_error_path_is_carried(): # 'buttons.a.global.tap: unknown key ...'
def test_empty_app_id_is_rejected(): ...  # 'buttons.a.apps: app ID must not be empty'
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement; collect errors into one list, raise once at the
  end. Write `config/config.example.toml` with every section commented, `buttons.lights`
  (`KEY_COMPOSE`, tap `["lights","cycle"]`, hold `["lights","off"]`) and `buttons.power`
  (`KEY_POWER`, tap `["systemctl","suspend"]`, hold `keys=["KEY_POWER"]`).
- [ ] **Step 4:** PASS. Commit `feat: add config loading and validation`.

### Task 6: Router — pass-through and held-key bookkeeping

**Files:** Create `src/bigscreen_remote/router.py`; Test `tests/unit/test_router_passthrough.py`

**Interfaces:**
- Consumes: `Config`, `InputEvent`, `KeySink`, `TvPort`, `AppTracker`, `ActionRunner`, `Clock`.
- Produces:
  `class Router: def __init__(self, config: Config, *, sink: KeySink, tv: TvPort, apps: AppTracker, actions: ActionRunner, clock: Clock)`;
  `handle(self, event: InputEvent) -> None`; `release_all(self) -> None` (releases every key
  forwarded as down, cancels every timer, forgets every decision);
  `set_config(self, config: Config) -> None` (calls `release_all` first).
  Internally one decision per `(device, code)`, made at value 1 and dropped at value 0.

- [ ] **Step 1: Failing tests** (helper `key(code, value, device="kbd")`):

```python
def test_press_repeat_release_are_forwarded_unchanged():   # sink.events == the three input events
def test_non_key_events_are_forwarded_verbatim():          # EV_REL, EV_MSC, EV_SYN
def test_release_without_press_is_forwarded():             # key already down when the daemon started
def test_release_all_releases_held_keys_once():
    # after press of KEY_UP: release_all() -> one (kbd, EV_KEY, KEY_UP, 0) + EV_SYN; second call adds nothing
def test_real_release_after_release_all_is_dropped():      # Review Focus 1: no double release
def test_same_code_on_two_devices_is_tracked_separately(): ...
def test_set_config_releases_held_keys(): ...
def test_sink_error_does_not_break_later_events(caplog): ...  # sink.write raises OSError once
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement only pass-through and bookkeeping (`tv.gate` is not
  consulted yet). **Step 4:** PASS. Commit `feat: add router pass-through`.

### Task 7: Router — volume ramp

**Files:** Modify `src/bigscreen_remote/router.py`; Test `tests/unit/test_router_volume.py`

**Interfaces:** Consumes `TvPort.volume(VolumeStep)`, `Clock.call_later`. Produces no new API.

- [ ] **Step 1: Failing tests:**

```python
def test_volume_key_is_never_forwarded():                # sink.events == []
def test_press_sends_one_step():                         # tv.volumes == [UP]
def test_ramp_starts_after_delay_then_repeats():
    # press; advance(0.399) -> 1 step; advance(0.001) -> 2; advance(0.3) -> 3; advance(0.3) -> 4
def test_release_stops_the_ramp():                       # after release, advance(5) adds nothing
def test_kernel_repeat_events_are_ignored():             # value 2 adds no step
def test_mute_is_one_step_and_never_ramps(): ...
def test_up_and_down_held_together_ramp_independently(): ...
def test_release_all_stops_the_ramp(): ...
def test_volume_while_another_key_is_held():             # Review Focus 5
def test_custom_volume_keys_from_config(): ...
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. Commit
  `feat: send volume keys to the TV with a hold ramp`.

### Task 8: Router — programmable buttons

**Files:** Modify `src/bigscreen_remote/router.py`; Test `tests/unit/test_router_buttons.py`

**Interfaces:** Consumes `ActionRunner.run(spec, owner=button.name)`, `AppTracker.active_app`.

- [ ] **Step 1: Failing tests:**

```python
def test_tap_only_fires_on_press_and_key_is_not_forwarded(): ...
def test_tap_only_with_repeat_fires_on_each_kernel_repeat(): ...
def test_tap_only_without_repeat_ignores_kernel_repeat(): ...
def test_tap_and_hold_short_press_fires_tap_on_release():   # release at 0.599 s
def test_tap_and_hold_long_press_fires_hold_once_at_threshold():  # at 0.6 s; release fires nothing
def test_hold_only_short_press_does_nothing(): ...
def test_global_binding_ignores_active_app(): ...
def test_local_binding_uses_active_app(): ...
def test_local_binding_falls_back_to_default(): ...
def test_local_binding_without_match_or_default_does_nothing_and_swallows(): ...
def test_unknown_app_uses_default(): ...                   # apps.active_app is None
def test_binding_is_resolved_at_press_time():              # app changes before release: old binding's tap fires
def test_actions_in_a_list_run_in_order(): ...
def test_re_press_before_hold_threshold_restarts_the_timer():  # Review Focus 5
def test_release_all_cancels_pending_hold_and_fires_nothing(): ...
def test_set_config_while_button_is_held_fires_nothing_on_release(): ...
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. Commit
  `feat: add programmable buttons with tap and hold`.

### Task 9: cec-client supervisor

**Files:** Create `scripts/capture-cec.sh`, `tests/fixtures/cec/*.txt`,
`tests/fixtures/fake_cec_client.py`, `src/bigscreen_remote/cec/client.py`; Test
`tests/component/test_cec_client.py`; Delete `tests/component/test_placeholder.py`

**Interfaces:**
- Consumes: `Frame`.
- Produces:
  - `parse_line(line: str) -> tuple[Frame, bool] | None` (`bool` is `outgoing`; `None` for any
    line that is not a well-formed traffic line)
  - `class CecClient: def __init__(self, argv: Sequence[str], *, on_frame: Callable[[Frame, bool], None], on_state: Callable[[bool], None], backoff: Sequence[float] = (1, 2, 4, 8, 16, 30), silence_s: float = 60.0)`;
    `async run(self) -> None` (supervise until cancelled); `send(self, command: str) -> None`
    (queued, dropped with a log line when not connected); `async restart(self) -> None`;
    `connected: bool`. Satisfies `CecBus`.
  - `client_argv(config: CecConfig) -> list[str]`

- [ ] **Step 1: Capture transcripts on the TV.** This needs Bigscreen's CEC off, which is a
  change on the TV: tell the owner before doing it and restore it afterwards if the daemon is not
  installed in the same session. `scripts/capture-cec.sh` stops nothing itself; it runs
  `cec-client` with the candidate flags (`-t r -o Bigscreen -d 8`, and without `-d` for
  comparison), feeds `pow 0`, `scan`, `as`, `volup`, `voldown`, `tx 1f:85`, `standby 0`, `on 0`
  with pauses, and saves stdout to `tests/fixtures/cec/<name>.txt`. Record in a comment at the
  top of `client.py`: the chosen flags, the traffic-line format, and how the daemon's own logical
  address shows in outgoing frames. Scrub nothing; the transcripts contain no personal data
  beyond device names, which are replaced with `TV` and `Soundbar`.
- [ ] **Step 2: Failing tests** for `parse_line`, one per distinct line shape found in the
  transcripts, plus:

```python
@pytest.mark.parametrize("line", ["", "garbage", "TRAFFIC: [ 12]\t>> ", "TRAFFIC: [ 12]\t>> zz:82",
                                  "DEBUG: [ 12]\tsomething", "TRAFFIC: [ 12]\t?? 1f:82", "\x00\xff"])
def test_parse_line_ignores(line): assert parse_line(line) is None
def test_every_transcript_line_parses_or_is_ignored():   # no exception over all fixtures
```

- [ ] **Step 3:** FAIL. Implement `parse_line`. PASS.
- [ ] **Step 4: Failing component tests** using `fake_cec_client.py` (a script that prints a
  transcript, echoes each stdin line as `<< …` traffic where applicable, and takes
  `--exit-after N`, `--hang`, `--partial-line`, `--refuse-start` flags):

```python
async def test_frames_reach_on_frame_with_direction(): ...
async def test_send_writes_a_line_to_stdin(): ...
async def test_state_goes_true_on_first_output_and_false_on_exit(): ...
async def test_child_exit_restarts_with_backoff():        # backoff=(0.01, 0.02); 3 starts observed
async def test_backoff_resets_after_a_healthy_run(): ...
async def test_silence_kills_and_restarts():              # --hang, silence_s=0.05
async def test_send_while_down_is_dropped_and_logged(caplog): ...
async def test_missing_executable_retries_and_logs_once(caplog): ...
async def test_exit_mid_line_does_not_raise(): ...        # --partial-line (Review Focus 2)
async def test_non_utf8_output_does_not_raise(): ...
async def test_cancel_terminates_the_child(): ...         # no orphan: pid is gone
async def test_restart_replaces_the_child(): ...
async def test_on_frame_exception_is_logged_and_reading_continues(caplog): ...
```

- [ ] **Step 5:** FAIL. Implement with `asyncio.create_subprocess_exec`; a ping (`ping`) is sent
  when nothing was read for `silence_s / 2`. PASS. Commit `feat: supervise cec-client`.

### Task 10: TV model

**Files:** Create `src/bigscreen_remote/cec/tv.py`; Test `tests/unit/test_tv.py`

**Interfaces:**
- Consumes: `CecBus`, `Frame`, `Opcode`, `UserControl`, `CecConfig`, `WakeConfig`, `Clock`.
- Produces:
  - `class Power(Enum): ON, STANDBY, UNKNOWN`; `class Source(Enum): SELF, OTHER, UNKNOWN`
  - `class Tv: def __init__(self, bus: CecBus, *, cec: CecConfig, wake: WakeConfig, clock: Clock, on_nav_key: Callable[[int, bool], None], on_change: Callable[[], None])`
  - `on_frame(self, frame: Frame, outgoing: bool) -> None`; `on_bus_state(self, connected: bool) -> None`
  - `start(self) -> None` (first poll, schedules the next); `stop(self) -> None`
  - `gate(self) -> bool`; `volume(self, step: VolumeStep) -> None`; `send(self, command: str) -> None`
  - `power_on()`, `standby()`, `make_active_source()`; `reclaim(self, gaps_s: Sequence[float]) -> None`
  - `set_config(self, cec: CecConfig, wake: WakeConfig) -> None`
  - properties `power: Power`, `source: Source`, `connected: bool`, `waking: bool`
  - Satisfies `TvPort`.

  Rules the tests pin: poll = `pow 0`, plus `tx {la}f:85` once the own logical address `la` is
  known from any outgoing frame. Report Power Status param `00` → ON, `01` → STANDBY, `02`
  (standby→on) → ON, `03` → STANDBY. Standby broadcast or directed from the TV → STANDBY. Active
  Source / Routing Change / Set Stream Path: initiator or target equal to own address → SELF,
  else OTHER. State not refreshed for `3 * poll_s` → UNKNOWN. Bus down → both UNKNOWN, wake
  cancelled.

- [ ] **Step 1: Failing tests:**

```python
def test_initial_state_is_unknown_and_gate_passes(): ...
def test_start_polls_power(): assert bus.sent == ["pow 0"]
def test_power_report_on_and_standby(): ...          # all four param values
def test_own_address_is_learned_from_outgoing_frames_then_source_is_requested(): ...
def test_active_source_self_and_other(): ...
def test_routing_change_away_marks_other(): ...
def test_standby_broadcast_marks_standby(): ...
def test_state_goes_unknown_after_three_missed_polls():   # advance(90) with no frames (Review Focus 3)
def test_bus_down_makes_everything_unknown_and_cancels_wake(): ...
def test_gate_when_standby_sends_on_and_as_and_swallows():
    # gate() is True; bus.sent[-2:] == ["on 0", "as"]; tv.waking
def test_gate_during_wake_swallows_without_resending(): ...
def test_wake_reasserts_active_source_at_2s_and_6s(): ...
def test_wake_ends_when_tv_reports_on_and_self(): ...     # then gate() is False
def test_wake_times_out_after_15s_and_gate_passes(): ...
def test_gate_when_on_other_input_sends_as_and_swallows_once():
    # first gate() True and sends "as"; an Active Source frame from self arrives; next gate() False
def test_gate_other_input_twice_without_reply_swallows_again_but_rate_limits_as(): ...  # one "as" per second
def test_gate_when_unknown_passes_and_queries(): ...      # False, and "pow 0" sent
def test_gate_when_wake_disabled_always_passes(): ...
def test_volume_tv_target():    # "tx {la}0:44:41" then "tx {la}0:45"
def test_volume_audio_target(): # destination 5
def test_volume_auto_switches_to_audio_after_feature_abort_from_tv(): ...   # frame 0{la}:00:44:xx
def test_volume_before_address_known_uses_named_command():  # "volup" / "voldown" / "mute"
def test_volume_when_bus_down_is_dropped_and_logged(caplog): ...
def test_nav_key_pressed_and_released():   # frame 0{la}:44:01 -> on_nav_key(KEY_UP, True); 0{la}:45 -> (KEY_UP, False)
def test_nav_key_not_addressed_to_us_is_ignored(): ...
def test_nav_unmapped_code_is_ignored(): ...
def test_nav_disabled(): ...
def test_nav_press_without_release_is_released_after_500ms(): ...
def test_reclaim_sends_as_on_the_schedule():   # gaps (2,4,8): "as" at 2, 6, 14
def test_on_change_fires_only_when_state_changes(): ...
def test_send_rejects_nothing_itself_and_forwards(): ...
def test_stop_cancels_timers(): ...
def test_set_config_applies_new_poll_and_target(): ...
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. Commit `feat: add TV model`.

### Task 11: Router — wake gate

**Files:** Modify `src/bigscreen_remote/router.py`; Test `tests/unit/test_router_wake.py`

**Interfaces:** Consumes `TvPort.gate() -> bool`, called once per key press (value 1), before the
volume and button checks.

- [ ] **Step 1: Failing tests:**

```python
def test_gated_press_swallows_press_repeats_and_release(): ...     # sink.events == []
def test_gated_volume_press_sends_no_volume(): ...
def test_gated_button_press_runs_no_action_even_on_release(): ...
def test_gate_is_asked_once_per_press_not_per_repeat(): ...
def test_key_pressed_before_gate_closed_still_gets_its_release():  # Review Focus 1
def test_key_swallowed_then_gate_opens_before_release_stays_swallowed(): ...
def test_pointer_motion_never_asks_the_gate(): ...
def test_mouse_button_asks_the_gate(): ...
def test_gate_exception_passes_the_key_through(caplog): ...        # tv.gate raises -> forwarded
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. Commit
  `feat: swallow presses that wake the TV or reclaim its input`.

### Task 12: evdev adapter

**Files:** Create `src/bigscreen_remote/adapters/__init__.py`, `adapters/evdev_io.py`; Test
`tests/component/test_evdev_io.py`

**Interfaces:**
- Consumes: `InputEvent`, `DeviceConfig`, `keycodes`.
- Produces:
  - `class EvdevIO: def __init__(self, device: DeviceConfig, *, on_event: Callable[[InputEvent], None], on_lost: Callable[[], None], rescan_s: float = 2.0, evdev: ModuleType | None = None)`
    (`evdev=None` imports the real module inside `__init__`)
  - `async run(self) -> None` (discover, grab, read, rescan until cancelled)
  - `write(event)`, `press(code)`, `release(code)` — satisfies `KeySink`
  - `close(self) -> None` (ungrab, close clones); `set_device(self, device: DeviceConfig) -> None`
  - `devices: tuple[str, ...]` (paths currently grabbed)

- [ ] **Step 1: Failing tests** against a fake `evdev` module (`FakeEvdev` in the test file:
  `list_devices`, `InputDevice` with `info`, `capabilities`, `grab`, `ungrab`, `async_read_loop`,
  `close`; `UInput` and `UInput.from_device` recording writes; `ecodes`):

```python
async def test_only_matching_vendor_and_product_are_grabbed(): ...
async def test_nodes_without_key_or_rel_events_are_skipped(): ...       # the EV_SYN-only node
async def test_one_clone_per_grabbed_node_and_one_action_keyboard(): ...
async def test_events_are_delivered_with_the_device_path(): ...
async def test_write_goes_to_the_clone_of_the_source_device(): ...
async def test_write_for_unknown_device_is_dropped(): ...
async def test_press_and_release_use_the_action_keyboard_and_sync(): ...
async def test_grab_failure_is_logged_once_and_retried(caplog): ...      # OSError(EBUSY) then success
async def test_unplug_calls_on_lost_closes_clones_and_rescans(): ...     # read raises OSError(ENODEV)
async def test_no_device_at_start_keeps_scanning(): ...
async def test_device_opening_error_is_skipped(): ...                    # InputDevice() raises
async def test_close_ungrabs_and_closes_everything(): ...
async def test_set_device_regrabs_with_the_new_ids(): ...
async def test_on_event_exception_is_logged_and_reading_continues(caplog): ...
def test_real_module_is_imported_lazily(monkeypatch): ...                # sys.modules["evdev"] stub
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. Commit `feat: add evdev adapter`.

### Task 13: KWin, D-Bus API and sleep adapters

**Files:** Create `src/bigscreen_remote/kwin/active-app.js`, `adapters/kwin.py`,
`adapters/dbus_api.py`, `adapters/sleep.py`; Test `tests/component/test_kwin.py`,
`test_dbus_api.py`, `test_sleep.py`

**Interfaces:**
- Produces:
  - `dbus_api.RemoteInterface(dbus_next.service.ServiceInterface)` named `org.bigscreen.Remote`,
    constructed with `tv: Tv`, `apps: KwinApps`, `reload: Callable[[], str]`; members exactly as
    the spec's D-Bus table; `SendCec` raises `DBusError("org.bigscreen.Remote.Error.InvalidFrame", …)`
    on a bad frame; `Reload` returns `""` or the error text; `notify(self) -> None` emits
    `PropertiesChanged` for changed properties.
  - `async dbus_api.serve(bus, iface) -> None` — exports and requests the name; raises
    `NameTaken(RuntimeError)` if not primary owner.
  - `class kwin.KwinApps: active_app: str | None; def report(self, app_id: str) -> None;`
    `async load(self, bus) -> None` (unload any old `bigscreen-remote` script, `loadScript`,
    `run`); `async watch(self, bus) -> None` (reload when `org.kde.KWin` changes owner). Satisfies
    `AppTracker`. An empty string from the script means no active app (`None`).
  - `class sleep.SleepWatcher: def __init__(self, *, before: Callable[[], Awaitable[None]], after: Callable[[], Awaitable[None]])`;
    `async run(self, bus) -> None` — takes a `delay` inhibitor (`what="sleep"`,
    `who="bigscreen-remote"`), on `PrepareForSleep(true)` awaits `before` (at most 4 s) then closes
    the inhibitor fd; on `false` awaits `after` and takes a new inhibitor.
  - `active-app.js`: on `workspace.windowActivated` and at load, calls `ReportActiveApp` with
    `desktopFileName || resourceClass || ""` of the active window.

- [ ] **Step 1: Failing tests** with hand-written fake bus/proxy objects (no real D-Bus):

```python
# test_dbus_api.py
async def test_methods_call_the_tv(): ...                   # PowerOn, Standby, MakeActiveSource, VolumeUp/Down, Mute
async def test_send_cec_validates_the_frame(): ...          # "1f:82:10:00" ok -> tv.send("tx 1f:82:10:00"); "zz" -> DBusError
async def test_report_active_app_updates_the_tracker(): ...
async def test_properties_reflect_tv_state(): ...           # "on"/"standby"/"unknown", "self"/"other"/"unknown"
async def test_notify_emits_only_changed_properties(): ...
async def test_reload_returns_error_text(): ...
async def test_serve_raises_when_name_is_taken(): ...
# test_kwin.py
async def test_load_unloads_then_loads_and_runs_the_script(): ...
async def test_load_failure_is_logged_and_active_app_stays_none(caplog): ...
async def test_kwin_restart_reloads_the_script(): ...
def test_report_empty_string_means_none(): ...
def test_script_file_is_packaged_and_calls_the_right_name(): ...   # text contains org.bigscreen.Remote, ReportActiveApp
# test_sleep.py
async def test_before_runs_then_inhibitor_is_released(): ...
async def test_slow_before_is_cut_off_after_4s(): ...
async def test_after_runs_on_resume_and_inhibitor_is_retaken(): ...
async def test_before_exception_still_releases_the_inhibitor(caplog): ...
async def test_logind_unavailable_is_logged_and_run_returns(caplog): ...
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. Add ruff per-file `F821` ignores for the D-Bus
  signature annotations in `dbus_api.py`. **Step 4:** PASS. Commit
  `feat: add KWin, D-Bus and sleep adapters`.

### Task 14: Daemon and CLI

**Files:** Create `src/bigscreen_remote/daemon.py`, `cli.py`, `__main__.py`; Test
`tests/component/test_daemon.py`, `test_cli.py`

**Interfaces:**
- Produces:
  - `class SubprocessRunner` (satisfies `CommandRunner`): one running command per `owner`
    argument is enforced by `ActionRunner`; `start` spawns with `start_new_session=True`, stdin
    closed, and kills the process group after `timeout_s`.
  - `class AsyncioClock` (satisfies `Clock`).
  - `class Daemon: def __init__(self, config_path: Path, *, io_factory=…, client_factory=…, session_bus_factory=…, system_bus_factory=…)`;
    `async run(self) -> None`; `reload(self) -> str` (`""` or the error text);
    `async shutdown(self) -> None`.
  - `cli.main(argv: Sequence[str] | None = None) -> int` with subcommands `run [--config PATH]`,
    `check-config [PATH]`, `keys [--config PATH]`; default config path
    `$XDG_CONFIG_HOME/bigscreen-remote/config.toml` (fallback `~/.config/...`). Exit codes: 0 ok,
    1 runtime failure, 2 config error or usage.

- [ ] **Step 1: Failing tests** (daemon wired with the fake evdev module, the fake `cec-client`
  script and fake buses):

```python
async def test_key_flows_from_evdev_to_uinput(): ...
async def test_volume_key_reaches_the_cec_client_stdin(): ...
async def test_tv_in_standby_first_press_is_swallowed_and_on_is_sent(): ...
async def test_cec_navigation_key_is_emitted_on_the_action_keyboard(): ...
async def test_sighup_reloads(): ...
async def test_file_change_reloads():                       # mtime poll
async def test_bad_reload_keeps_old_config_and_reports(caplog):   # Review Focus 4
async def test_half_written_file_keeps_old_config(): ...           # invalid TOML then valid
async def test_reload_with_new_device_ids_regrabs(): ...
async def test_reload_while_key_held_releases_it_once(): ...       # Review Focus 1
async def test_device_lost_releases_held_keys(): ...
async def test_suspend_releases_keys_and_sends_standby(): ...
async def test_suspend_without_standby_setting_sends_nothing(): ...
async def test_resume_restarts_cec_powers_on_runs_commands_and_reclaims(): ...
async def test_session_bus_unavailable_still_passes_keys(caplog): ...
async def test_name_taken_makes_run_fail(): ...
async def test_shutdown_releases_keys_ungrabs_and_stops_the_child(): ...
async def test_sigterm_shuts_down_cleanly(): ...
def test_runner_kills_after_timeout(): ...
def test_runner_missing_program_returns_false(caplog): ...
# test_cli.py
def test_check_config_ok(capsys): ...            # exit 0, prints "OK"
def test_check_config_lists_every_error(capsys): ...   # exit 2, one line per error on stderr
def test_run_with_bad_config_exits_2(capsys): ...
def test_keys_prints_names(capsys): ...          # "KEY_COMPOSE (127) on <device name>"
def test_no_subcommand_prints_usage(capsys): ... # exit 2
def test_main_module_calls_cli(monkeypatch): ...
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. Every long-running part (evdev, CEC client, session
  bus services, sleep watcher, mtime poll) is its own task; a failure in any except evdev is
  logged and that part is retried or left off, never fatal. **Step 4:** PASS, and
  `python -m pytest --cov --cov-report=term-missing` shows 100%. Commit
  `feat: add daemon wiring and command line`.

### Task 15: Install, service, lights and docs

**Files:** Create `install.sh`, `uninstall.sh`, `systemd/bigscreen-remote.service`,
`udev/70-bigscreen-remote.rules`, `contrib/lights/lights.py`, `scripts/smoke-tv.sh`; Modify
`README.md`, `AGENTS.md`; Test `tests/component/test_install.py`

**Interfaces:**
- Consumes: `bigscreen-remote check-config`, `config/config.example.toml`.
- Produces: `install.sh [--source DIR] [--no-start]`, honouring `HOME`, `XDG_CONFIG_HOME` and
  `BIGSCREEN_REMOTE_SYSTEMCTL` / `BIGSCREEN_REMOTE_KWRITECONFIG` (command overrides for tests).

- [ ] **Step 1: Failing tests** running the scripts in a temp `HOME` with stub `systemctl` and
  `kwriteconfig6` on `PATH` that record their arguments:

```python
def test_install_creates_venv_config_and_unit(): ...
def test_install_keeps_an_existing_config(): ...
def test_install_turns_bigscreen_cec_off(): ...            # stub kwriteconfig6 got cecEnabled false
def test_install_enables_and_starts_the_unit(): ...        # daemon-reload, enable --now
def test_install_no_start(): ...
def test_install_reports_missing_uinput_access(): ...      # prints the udev rule path and usermod line, exit 1
def test_install_prints_sudo_commands_for_old_services_and_runs_none(): ...   # no "sudo" call recorded
def test_install_disables_remote_lights_service_when_present(): ...
def test_install_rejects_an_invalid_existing_config(): ...  # check-config fails -> exit 1, unit not restarted
def test_uninstall_reverses_it_and_keeps_the_config(): ...
def test_unit_file_settings(): ...   # Restart=on-failure, NoNewPrivileges=true, PartOf=graphical-session.target
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. Find the real file and key for Bigscreen's
  `cecEnabled` on the TV first (`kreadconfig6`, or grep `~/.config` after toggling it in
  Bigscreen's settings) and use exactly that. Port `remote-lights.py` to
  `contrib/lights/lights.py` (`cycle`, `off`; state in
  `$XDG_STATE_HOME/bigscreen-remote/lights`), keeping its HyperHDR/LedFx/WLED behaviour.
  `scripts/smoke-tv.sh` walks the hardware checks listed in Task 16. **Step 4:** PASS.
- [ ] **Step 5:** Write `README.md`: what it does, install, config reference (every setting with
  its default), binding examples, `keys` and `check-config`, D-Bus API table, migration from the
  old scripts, troubleshooting (grab busy, CEC port locked, unknown TV state). Update
  `AGENTS.md`'s checklist. Commit `feat: add installer, service unit and docs`.

### Task 16: Hardware verification on the TV

No new source files. Each check is run over SSH with the owner present, and its result is written
to `docs/verification.md`. Before starting, the owner runs the sudo commands from `AGENTS.md` to
retire the old root services (the daemon cannot grab the remote while `cec-remote.py` holds it).

- [ ] **Step 1:** `install.sh` on the TV; `systemctl --user status bigscreen-remote` is active;
  `journalctl --user -u bigscreen-remote` shows four nodes grabbed and CEC connected.
- [ ] **Step 2:** `bigscreen-remote keys` (service stopped): record every button's key name; put
  the second spare button's name in the config and in `AGENTS.md`'s open items.
- [ ] **Step 3:** Pass-through: arrows, OK, Back, Home and the air mouse feel as before.
- [ ] **Step 4:** Volume up/down/mute change TV or soundbar volume; PC volume in
  `wpctl get-volume @DEFAULT_AUDIO_SINK@` is unchanged; holding ramps.
- [ ] **Step 5:** Wake: TV in standby, one press turns it on and switches to the PC; the press
  does not move the selection. TV on another input: one press switches back.
- [ ] **Step 6:** Lights button: tap cycles, hold turns off. Per-app binding fires only in its app.
- [ ] **Step 7:** Suspend and resume: TV goes to standby, comes back on the PC's input, the remote
  works without restarting the service.
- [ ] **Step 8:** Unplug and replug the receiver: remote works again within a few seconds.
  `kill -9` the daemon: the remote works as a plain keyboard until systemd restarts it.
- [ ] **Step 9:** `gdbus call --session -d org.bigscreen.Remote -o /org/bigscreen/Remote -m
  org.bigscreen.Remote.VolumeUp` changes the volume. Commit `docs: record hardware verification`,
  merge the pull request once `report / CI passed` is green.
