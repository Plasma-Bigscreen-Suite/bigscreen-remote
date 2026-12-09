from pathlib import Path

import pytest

from bigscreen_remote import keycodes
from bigscreen_remote.actions import CecSpec, CommandSpec, KeysSpec
from bigscreen_remote.cec.frames import UserControl
from bigscreen_remote.config import ConfigError, load, parse

ROOT = Path(__file__).parents[2]
BOTH = (
    "buttons.star: has a global binding, so it cannot also have per-app bindings "
    '(remove "global" or remove "apps"/"default")'
)


def errors_of(text):
    with pytest.raises(ConfigError) as error:
        parse(text)
    return error.value.errors


def test_empty_text_gives_defaults():
    c = parse("")
    assert (c.device.vendor, c.device.product) == (0x1915, 0x1025)
    assert (c.timing.hold_ms, c.timing.ramp_delay_ms, c.timing.ramp_period_ms) == (600, 400, 300)
    assert (c.cec.client, c.cec.osd_name, c.cec.volume_target, c.cec.poll_s) == (
        "cec-client",
        "Bigscreen",
        "auto",
        30.0,
    )
    assert c.cec.navigation_enabled
    assert c.cec.navigation[UserControl.SELECT] == keycodes.code("KEY_ENTER")
    assert c.cec.navigation[UserControl.EXIT] == keycodes.code("KEY_BACK")
    assert c.cec.navigation[UserControl.ROOT_MENU] == keycodes.code("KEY_HOMEPAGE")
    assert (c.volume.up, c.volume.down, c.volume.mute) == (115, 114, 113)
    assert (c.wake.enabled, c.wake.timeout_s, c.wake.reassert_s) == (True, 15.0, (2.0, 6.0))
    assert c.sleep.standby_tv_on_suspend
    assert c.sleep.resume_commands == ()
    assert c.sleep.reclaim_gaps_s == (2.0, 4.0, 8.0, 16.0, 32.0, 64.0)
    assert c.sleep.resume_delay_s == 5.0
    assert c.buttons == {}


def test_example_config_loads():
    c = load(ROOT / "config" / "config.example.toml")
    lights = c.buttons[keycodes.code("KEY_COMPOSE")]
    assert lights.name == "lights"
    assert lights.global_.tap == (CommandSpec(("lights", "cycle")),)
    assert lights.global_.hold == (CommandSpec(("lights", "off")),)
    power = c.buttons[keycodes.code("KEY_POWER")]
    assert power.global_.tap == (CommandSpec(("systemctl", "suspend")),)
    menu = ("qdbus6", "org.kde.LogoutPrompt", "/LogoutPrompt", "promptAll")
    assert power.global_.hold == (CommandSpec(menu),)


def test_every_section_can_be_set():
    c = parse(
        """
        [device]
        vendor = 0x1234
        product = 1
        [timing]
        hold_ms = 800
        ramp_delay_ms = 500
        ramp_period_ms = 100
        [cec]
        client = "/usr/bin/cec-client"
        osd_name = "PC"
        volume_target = "audio"
        poll_s = 10
        [cec.navigation]
        enabled = false
        keys = { exit = "KEY_ESC" }
        [volume]
        up = "KEY_F1"
        down = "KEY_F2"
        mute = "KEY_F3"
        [wake]
        enabled = false
        timeout_s = 20
        reassert_s = [1, 2.5]
        [sleep]
        standby_tv_on_suspend = false
        resume_commands = [["kscreen-doctor", "--dpms", "off"], ["true"]]
        reclaim_gaps_s = [1]
        resume_delay_s = 2
        """
    )
    assert (c.device.vendor, c.device.product) == (0x1234, 1)
    assert c.timing.hold_ms == 800
    assert (c.cec.client, c.cec.osd_name, c.cec.volume_target, c.cec.poll_s) == (
        "/usr/bin/cec-client",
        "PC",
        "audio",
        10.0,
    )
    assert not c.cec.navigation_enabled
    assert c.cec.navigation[UserControl.EXIT] == keycodes.code("KEY_ESC")
    assert c.cec.navigation[UserControl.UP] == keycodes.code("KEY_UP")
    assert c.volume.up == keycodes.code("KEY_F1")
    assert (c.wake.enabled, c.wake.timeout_s, c.wake.reassert_s) == (False, 20.0, (1.0, 2.5))
    assert not c.sleep.standby_tv_on_suspend
    assert c.sleep.resume_commands == (("kscreen-doctor", "--dpms", "off"), ("true",))
    assert c.sleep.reclaim_gaps_s == (1.0,)
    assert c.sleep.resume_delay_s == 2.0


def test_global_and_apps_is_rejected():
    text = """
    [buttons.star]
    key = "KEY_F5"
    global = { tap = { cec = "as" } }
    [buttons.star.apps."org.kde.dolphin"]
    tap = { cec = "mute" }
    """
    assert errors_of(text) == [BOTH]


def test_global_and_default_is_rejected():
    text = """
    [buttons.star]
    key = "KEY_F5"
    global = { tap = { cec = "as" } }
    default = { tap = { cec = "mute" } }
    """
    assert errors_of(text) == [BOTH]


def test_local_button_with_default_and_apps():
    c = parse(
        """
        [buttons.star]
        key = "KEY_F5"
        default = { tap = { keys = ["KEY_LEFTMETA"] } }
        [buttons.star.apps."org.kde.dolphin"]
        hold = { cec = "tx 15:44:41" }
        """
    )
    star = c.buttons[keycodes.code("KEY_F5")]
    assert star.global_ is None
    assert star.default.tap == (KeysSpec((keycodes.code("KEY_LEFTMETA"),)),)
    assert star.apps["org.kde.dolphin"].hold == (CecSpec("tx 15:44:41"),)
    assert star.apps["org.kde.dolphin"].tap == ()


def test_tap_accepts_a_list_of_actions():
    c = parse(
        """
        [buttons.a]
        key = "KEY_F5"
        global = { tap = [{ cec = "as" }, { keys = ["KEY_ENTER"] }], repeat = true }
        """
    )
    binding = c.buttons[keycodes.code("KEY_F5")].global_
    assert binding.tap == (CecSpec("as"), KeysSpec((28,)))
    assert binding.repeat


def test_all_errors_are_reported_together():
    text = """
    [timing]
    hold_ms = 0
    [cec]
    volume_target = "amp"
    [buttons.a]
    key = "KEY_NOPE"
    global = { tap = { cec = "as" } }
    """
    assert len(errors_of(text)) == 3


@pytest.mark.parametrize(
    "text,needle",
    [
        ("[timing]\nhold_ms = -1", "timing.hold_ms: must be greater than 0"),
        ("[timing]\nhold_ms = 'x'", "timing.hold_ms: must be an integer"),
        ("[timing]\nhold_ms = true", "timing.hold_ms: must be an integer"),
        ("[timing]\nbogus = 1", "timing.bogus: unknown setting"),
        ("[nope]\n", "nope: unknown section"),
        ("timing = 5", "timing: must be a table"),
        ("[cec]\nvolume_target = 'amp'", 'cec.volume_target: must be one of "tv", "audio", "auto"'),
        ("[cec]\nosd_name = ''", "cec.osd_name: must be text that is not empty"),
        ("[cec]\nosd_name = 'A name that is far too long'", "cec.osd_name: must be at most 14 characters"),
        ("[cec]\npoll_s = 0", "cec.poll_s: must be greater than 0"),
        ("[cec]\npoll_s = 'x'", "cec.poll_s: must be a number"),
        ("[cec]\nnavigation = 5", "cec.navigation: must be a table"),
        ("[cec.navigation]\nenabled = 'yes'", "cec.navigation.enabled: must be true or false"),
        ("[cec.navigation]\nkeys = 5", "cec.navigation.keys: must be a table"),
        ("[cec.navigation]\nkeys = { warp = 'KEY_UP' }", "cec.navigation.keys.warp: unknown CEC button"),
        ("[cec.navigation]\nkeys = { up = 'KEY_NOPE' }", "cec.navigation.keys.up: unknown key 'KEY_NOPE'"),
        ("[volume]\nup = 5", "volume.up: must be a key name"),
        ("[volume]\nup = 'KEY_VOLUMEDOWN'", "volume.down: KEY_VOLUMEDOWN is already used by volume.up"),
        ("[buttons]\na = 5", "buttons.a: must be a table"),
        ("buttons = 5", "buttons: must be a table"),
        ("[buttons.a]\n", "buttons.a.key: is required"),
        ("[buttons.a]\nkey='KEY_NOPE'\nglobal={tap={cec='as'}}", "buttons.a.key: unknown key 'KEY_NOPE'"),
        ("[buttons.a]\nkey='KEY_F5'", "buttons.a: needs a global binding or per-app bindings"),
        ("[buttons.a]\nkey='KEY_F5'\nglobal={}", "buttons.a.global: needs tap, hold or double"),
        ("[buttons.a]\nkey='KEY_F5'\nglobal=5", "buttons.a.global: must be a table"),
        (
            "[buttons.a]\nkey='KEY_F5'\nglobal={tap={cec='as'},extra=1}",
            "buttons.a.global.extra: unknown setting",
        ),
        ("[buttons.a]\nkey='KEY_F5'\nglobal={tap={cec='as'}}\nextra=1", "buttons.a.extra: unknown setting"),
        (
            "[buttons.a]\nkey='KEY_F5'\nglobal={hold={cec='as'},repeat=true}",
            "buttons.a.global.repeat: only allowed with tap alone",
        ),
        (
            "[buttons.a]\nkey='KEY_F5'\nglobal={tap={cec='as'},repeat=1}",
            "buttons.a.global.repeat: must be true or false",
        ),
        ("[buttons.a]\nkey='KEY_F5'\nglobal={tap=[]}", "buttons.a.global: needs tap, hold or double"),
        (
            "[buttons.a]\nkey='KEY_F5'\nglobal={tap=[{cec='as'},{cec='x'}]}",
            "buttons.a.global.tap[1]: unknown CEC command",
        ),
        ("[buttons.a]\nkey='KEY_F5'\napps=5", "buttons.a.apps: must be a table"),
        (
            "[buttons.a]\nkey='KEY_F5'\nglobal={tap={cec='as'},release={cec='mute'}}",
            "buttons.a.global.release: only allowed with hold",
        ),
        (
            "[buttons.a]\nkey='KEY_F5'\nglobal={tap={cec='as'},press={cec='mute'}}",
            "buttons.a.global.press: only allowed with hold",
        ),
        (
            "[buttons.a]\nkey='KEY_F5'\nglobal={hold={cec='as'},release={cec='x'}}",
            "buttons.a.global.release: unknown CEC command",
        ),
        ("[device]\nvendor = 70000", "device.vendor: must be between 0 and 65535"),
        ("[device]\nvendor = 'x'", "device.vendor: must be an integer"),
        ("[wake]\nreassert_s = [2, 'x']", "wake.reassert_s: must be a list of numbers greater than 0"),
        ("[wake]\nreassert_s = 5", "wake.reassert_s: must be a list of numbers greater than 0"),
        ("[wake]\nreassert_s = [0]", "wake.reassert_s: must be a list of numbers greater than 0"),
        ("[sleep]\nresume_commands = ['ls']", "sleep.resume_commands: must be a list of commands"),
        ("[sleep]\nresume_commands = [[]]", "sleep.resume_commands: must be a list of commands"),
        ("[sleep]\nresume_commands = 5", "sleep.resume_commands: must be a list of commands"),
    ],
)
def test_validation_errors(text, needle):
    assert any(needle in error for error in errors_of(text)), errors_of(text)


def test_two_buttons_on_one_key():
    text = """
    [buttons.a]
    key = "KEY_F5"
    global = { tap = { cec = "as" } }
    [buttons.b]
    key = "KEY_F5"
    global = { tap = { cec = "as" } }
    """
    assert errors_of(text) == ["buttons.b.key: KEY_F5 is already used by buttons.a"]


def test_invalid_toml_reports_line():
    errors = errors_of("[timing\nhold_ms = 1")
    assert len(errors) == 1
    assert errors[0].startswith("config: invalid TOML")
    assert "line 1" in errors[0]


def test_load_missing_file(tmp_path):
    with pytest.raises(ConfigError) as error:
        load(tmp_path / "missing.toml")
    assert error.value.errors == [
        f"config: cannot read {tmp_path / 'missing.toml'}: No such file or directory"
    ]


def test_load_file_that_is_not_utf8(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ConfigError) as error:
        load(path)
    assert error.value.errors[0].startswith("config: invalid TOML")


def test_action_error_path_is_carried():
    text = "[buttons.a]\nkey='KEY_F5'\nglobal={tap={keys=['KEY_NOPE']}}"
    assert errors_of(text) == ["buttons.a.global.tap: unknown key 'KEY_NOPE'"]


def test_empty_app_id_is_rejected():
    text = "[buttons.a]\nkey='KEY_F5'\n[buttons.a.apps.'']\ntap={cec='as'}"
    assert errors_of(text) == ["buttons.a.apps: app ID must not be empty"]


def test_error_text_lists_every_error():
    with pytest.raises(ConfigError) as error:
        parse("[timing]\nhold_ms = 0\nbogus = 1")
    assert str(error.value) == "timing.hold_ms: must be greater than 0\ntiming.bogus: unknown setting"


def test_binding_for_global_ignores_the_app():
    button = parse("[buttons.a]\nkey='KEY_F5'\nglobal={tap={cec='as'}}").buttons[keycodes.code("KEY_F5")]
    assert button.binding_for("org.kde.dolphin") is button.global_
    assert button.binding_for(None) is button.global_


def test_binding_for_local_picks_the_app_then_the_default():
    text = "[buttons.a]\nkey='KEY_F5'\ndefault={tap={cec='as'}}\n"
    text += "[buttons.a.apps.'org.kde.dolphin']\ntap={cec='mute'}"
    button = parse(text).buttons[keycodes.code("KEY_F5")]
    assert button.binding_for("org.kde.dolphin") is button.apps["org.kde.dolphin"]
    assert button.binding_for("other") is button.default
    assert button.binding_for(None) is button.default


def test_binding_for_local_without_default_is_none():
    text = "[buttons.a]\nkey='KEY_F5'\n[buttons.a.apps.'org.kde.dolphin']\ntap={cec='mute'}"
    assert parse(text).buttons[keycodes.code("KEY_F5")].binding_for("other") is None


def test_a_volume_key_can_be_a_button_too():
    parsed = parse("[buttons.a]\nkey='KEY_VOLUMEUP'\nglobal={hold={cec='as'}}")
    assert parsed.buttons[parsed.volume.up].name == "a"


def test_press_and_release_go_with_a_hold():
    config = parse(
        "[buttons.a]\nkey='KEY_F5'\n"
        "global={press={cec='on'},tap={cec='as'},hold={cec='mute'},release=[{cec='volup'},{cec='voldown'}]}"
    )
    binding = config.buttons[keycodes.code("KEY_F5")].global_
    assert binding.press == (CecSpec("on"),)
    assert binding.tap == (CecSpec("as"),)
    assert binding.hold == (CecSpec("mute"),)
    assert binding.release == (CecSpec("volup"), CecSpec("voldown"))
    assert (
        parse("[buttons.a]\nkey='KEY_F5'\nglobal={tap={cec='as'}}")
        .buttons[keycodes.code("KEY_F5")]
        .global_.release
        == ()
    )


def test_press_and_release_in_a_when_entry():
    config = parse(
        "[state.s]\nservice='org.example.A'\npath='/a'\ninterface='org.example.A'\nproperty='State'\n"
        "[buttons.a]\nkey='KEY_F5'\n"
        "when=[{state='s', equals='idle', hold={cec='mute'}, release={cec='as'}}]"
    )
    (condition,) = config.buttons[keycodes.code("KEY_F5")].when
    assert condition.binding.release == (CecSpec("as"),)
    assert "buttons.a.when[0].release: only allowed with hold" in errors_of(
        "[state.s]\nservice='org.example.A'\npath='/a'\ninterface='org.example.A'\nproperty='State'\n"
        "[buttons.a]\nkey='KEY_F5'\nwhen=[{state='s', equals='idle', tap={cec='mute'}, release={cec='as'}}]"
    )


def test_a_double_tap_is_a_gesture_of_its_own():
    c = parse("[buttons.a]\nkey='KEY_F5'\nglobal={ tap={cec='as'}, double={cec='mute'} }")
    binding = c.buttons[keycodes.code("KEY_F5")].binding_for(None)
    assert (binding.tap, binding.double) == ((CecSpec("as"),), (CecSpec("mute"),))
    assert c.timing.double_ms == 300
    alone = parse("[timing]\ndouble_ms=450\n[buttons.a]\nkey='KEY_F5'\nglobal={ double={cec='mute'} }")
    assert alone.buttons[keycodes.code("KEY_F5")].binding_for(None).tap == ()
    assert alone.timing.double_ms == 450


@pytest.mark.parametrize(
    "text, message",
    [
        ("[timing]\ndouble_ms = 0", "timing.double_ms: must be greater than 0"),
        (
            "[buttons.a]\nkey='KEY_F5'\nglobal={ tap={cec='as'}, double={cec='mute'}, repeat=true }",
            "buttons.a.global.repeat: only allowed with tap alone",
        ),
        (
            "[buttons.a]\nkey='KEY_F5'\nglobal={ double={cec='mute'}, repeat=true }",
            "buttons.a.global.repeat: only allowed with tap alone",
        ),
        ("[buttons.a]\nkey='KEY_F5'\nglobal={ double=[] }", "buttons.a.global: needs tap, hold or double"),
    ],
)
def test_double_tap_validation(text, message):
    with pytest.raises(ConfigError) as error:
        parse(text)
    assert message in error.value.errors
