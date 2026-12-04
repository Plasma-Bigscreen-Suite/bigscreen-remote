from bigscreen_remote.actions import CecSpec
from tests.unit.router_helpers import Rig

TAP = "[buttons.a]\nkey = 'KEY_F5'\nglobal = { tap = { cec = 'as' } }"
TAP_REPEAT = "[buttons.a]\nkey = 'KEY_F5'\nglobal = { tap = { cec = 'as' }, repeat = true }"
BOTH = "[buttons.a]\nkey = 'KEY_F5'\nglobal = { tap = { cec = 'as' }, hold = { cec = 'mute' } }"
HOLD = "[buttons.a]\nkey = 'KEY_F5'\nglobal = { hold = { cec = 'mute' } }"
LOCAL = """
[buttons.a]
key = 'KEY_F5'
[buttons.a.apps.'org.kde.dolphin']
tap = { cec = 'volup' }
hold = { cec = 'voldown' }
"""
LOCAL_DEFAULT = LOCAL.replace("key = 'KEY_F5'", "key = 'KEY_F5'\ndefault = { tap = { cec = 'as' } }")
AS, MUTE, VOLUP, VOLDOWN = CecSpec("as"), CecSpec("mute"), CecSpec("volup"), CecSpec("voldown")


def test_tap_only_fires_on_press_and_key_is_not_forwarded():
    rig = Rig(TAP)
    rig.press("KEY_F5")
    assert rig.actions.ran == [(AS, "a")]
    rig.release("KEY_F5")
    assert rig.actions.ran == [(AS, "a")]
    assert rig.sink.events == []


def test_tap_only_with_repeat_fires_on_each_kernel_repeat():
    rig = Rig(TAP_REPEAT)
    rig.press("KEY_F5")
    rig.repeat("KEY_F5")
    rig.repeat("KEY_F5")
    assert rig.ran == [AS, AS, AS]


def test_tap_only_without_repeat_ignores_kernel_repeat():
    rig = Rig(TAP)
    rig.press("KEY_F5")
    rig.repeat("KEY_F5")
    assert rig.ran == [AS]


def test_tap_and_hold_short_press_fires_tap_on_release():
    rig = Rig(BOTH)
    rig.press("KEY_F5")
    rig.clock.advance(0.599)
    assert rig.ran == []
    rig.release("KEY_F5")
    assert rig.ran == [AS]
    rig.clock.advance(5)
    assert rig.ran == [AS]


def test_tap_and_hold_long_press_fires_hold_once_at_threshold():
    rig = Rig(BOTH)
    rig.press("KEY_F5")
    rig.clock.advance(0.6)
    assert rig.ran == [MUTE]
    rig.repeat("KEY_F5")
    rig.clock.advance(5)
    rig.release("KEY_F5")
    assert rig.ran == [MUTE]


def test_hold_threshold_comes_from_the_config():
    rig = Rig("[timing]\nhold_ms = 1000\n" + BOTH)
    rig.press("KEY_F5")
    rig.clock.advance(0.9)
    assert rig.ran == []
    rig.clock.advance(0.1)
    assert rig.ran == [MUTE]


def test_hold_only_short_press_does_nothing():
    rig = Rig(HOLD)
    rig.press("KEY_F5")
    rig.release("KEY_F5")
    assert rig.ran == []
    assert rig.sink.events == []


def test_global_binding_ignores_active_app():
    rig = Rig(TAP)
    rig.apps.active_app = "org.kde.dolphin"
    rig.press("KEY_F5")
    assert rig.ran == [AS]


def test_local_binding_uses_active_app():
    rig = Rig(LOCAL)
    rig.apps.active_app = "org.kde.dolphin"
    rig.press("KEY_F5")
    rig.release("KEY_F5")
    assert rig.ran == [VOLUP]


def test_local_binding_falls_back_to_default():
    rig = Rig(LOCAL_DEFAULT)
    rig.apps.active_app = "org.kde.konsole"
    rig.press("KEY_F5")
    assert rig.ran == [AS]


def test_local_binding_without_match_or_default_does_nothing_and_swallows():
    rig = Rig(LOCAL)
    rig.apps.active_app = "org.kde.konsole"
    rig.press("KEY_F5")
    rig.repeat("KEY_F5")
    rig.release("KEY_F5")
    assert rig.ran == []
    assert rig.sink.events == []


def test_unknown_app_uses_default():
    rig = Rig(LOCAL_DEFAULT)
    rig.press("KEY_F5")
    assert rig.ran == [AS]


def test_binding_is_resolved_at_press_time():
    rig = Rig(LOCAL_DEFAULT)
    rig.apps.active_app = "org.kde.dolphin"
    rig.press("KEY_F5")
    rig.apps.active_app = "org.kde.konsole"
    rig.release("KEY_F5")
    assert rig.ran == [VOLUP]


def test_actions_in_a_list_run_in_order():
    rig = Rig("[buttons.a]\nkey = 'KEY_F5'\nglobal = { tap = [{ cec = 'mute' }, { cec = 'as' }] }")
    rig.press("KEY_F5")
    assert rig.ran == [MUTE, AS]


def test_re_press_before_hold_threshold_restarts_the_timer():
    rig = Rig(BOTH)
    rig.press("KEY_F5")
    rig.clock.advance(0.4)
    rig.press("KEY_F5")
    rig.clock.advance(0.4)
    assert rig.ran == []
    rig.clock.advance(0.2)
    assert rig.ran == [MUTE]


def test_quick_double_tap_fires_tap_twice():
    rig = Rig(BOTH)
    for _ in range(2):
        rig.press("KEY_F5")
        rig.clock.advance(0.1)
        rig.release("KEY_F5")
    rig.clock.advance(5)
    assert rig.ran == [AS, AS]


def test_release_all_cancels_pending_hold_and_fires_nothing():
    rig = Rig(BOTH)
    rig.press("KEY_F5")
    rig.router.release_all()
    rig.clock.advance(5)
    rig.release("KEY_F5")
    assert rig.ran == []
    assert rig.sink.events == []


def test_set_config_while_button_is_held_fires_nothing_on_release():
    rig = Rig(BOTH)
    rig.press("KEY_F5")
    rig.router.set_config(rig.router.config)
    rig.release("KEY_F5")
    assert rig.ran == []


def test_set_config_applies_new_bindings():
    rig = Rig(TAP)
    rig.router.set_config(Rig(HOLD).router.config)
    rig.press("KEY_F5")
    assert rig.ran == []
    rig.clock.advance(0.6)
    assert rig.ran == [MUTE]


def test_button_and_volume_held_together():
    rig = Rig(BOTH)
    rig.press("KEY_VOLUMEUP")
    rig.press("KEY_F5")
    rig.clock.advance(0.1)
    rig.release("KEY_F5")
    rig.clock.advance(0.3)
    assert rig.ran == [AS]
    assert len(rig.tv.volumes) == 2


def test_each_button_action_is_logged(caplog):
    import logging

    rig = Rig(BOTH)
    with caplog.at_level(logging.INFO):
        rig.press("KEY_F5")
        rig.release("KEY_F5")
        rig.press("KEY_F5")
        rig.clock.advance(0.6)
        rig.release("KEY_F5")
    assert [record.getMessage() for record in caplog.records] == ["Button a: press", "Button a: hold"]
