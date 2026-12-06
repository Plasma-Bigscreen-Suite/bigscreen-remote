"""A button with press, tap, hold and release, as the assistant's push-to-talk button is set up:
the order the actions run in, with a fake clock."""

from bigscreen_remote.actions import CecSpec, KeysSpec
from bigscreen_remote.ports import VolumeStep
from tests.unit.router_helpers import K, Rig

DOWN, TAP, HOLD, UP = CecSpec("as"), CecSpec("mute"), CecSpec("volup"), CecSpec("voldown")
A, B, C, D = (KeysSpec((K(name),)) for name in ("KEY_A", "KEY_B", "KEY_C", "KEY_D"))
TALK = """
[buttons.voice]
key = 'KEY_VOICECOMMAND'
[buttons.voice.global]
press = { cec = 'as' }
tap = { cec = 'mute' }
hold = { cec = 'volup' }
release = { cec = 'voldown' }
"""
OTHER = """
[buttons.other]
key = 'KEY_F5'
[buttons.other.global]
press = { keys = ['KEY_A'] }
tap = { keys = ['KEY_B'] }
hold = { keys = ['KEY_C'] }
release = { keys = ['KEY_D'] }
"""
NO_TAP = """
[buttons.voice]
key = 'KEY_VOICECOMMAND'
global = { hold = { cec = 'volup' }, release = { cec = 'voldown' } }
"""


def test_a_short_press_runs_press_at_once_then_tap_and_never_release():
    rig = Rig(TALK)
    rig.press("KEY_VOICECOMMAND")
    assert rig.ran == [DOWN]  # at the moment the button goes down
    rig.clock.advance(0.599)
    assert rig.ran == [DOWN]
    rig.release("KEY_VOICECOMMAND")
    assert rig.ran == [DOWN, TAP]
    rig.clock.advance(5)
    assert rig.ran == [DOWN, TAP]
    assert rig.actions.quiet == []
    assert rig.sink.events == []


def test_a_hold_runs_press_then_hold_then_release_once():
    rig = Rig(TALK)
    rig.press("KEY_VOICECOMMAND")
    rig.clock.advance(0.6)
    assert rig.ran == [DOWN, HOLD]
    rig.clock.advance(10)
    rig.release("KEY_VOICECOMMAND")
    assert rig.ran == [DOWN, HOLD, UP]
    assert rig.actions.quiet == [UP]  # the release is quiet
    rig.release("KEY_VOICECOMMAND")  # a stray second release
    assert rig.ran == [DOWN, HOLD, UP]


def test_kernel_auto_repeat_while_held_runs_nothing_more():
    rig = Rig(TALK)
    rig.press("KEY_VOICECOMMAND")
    for _ in range(3):
        rig.clock.advance(0.1)
        rig.repeat("KEY_VOICECOMMAND")
    rig.clock.advance(0.3)
    for _ in range(20):
        rig.clock.advance(0.1)
        rig.repeat("KEY_VOICECOMMAND")
    rig.release("KEY_VOICECOMMAND")
    assert rig.ran == [DOWN, HOLD, UP]
    assert rig.sink.events == []


def test_two_buttons_at_once_keep_their_own_order():
    rig = Rig(TALK + OTHER)
    rig.press("KEY_VOICECOMMAND")
    rig.clock.advance(0.3)
    rig.press("KEY_F5")
    rig.clock.advance(0.3)  # the voice button is held now, the other not yet
    rig.release("KEY_F5")  # a tap of the other one
    rig.clock.advance(1)
    rig.release("KEY_VOICECOMMAND")
    assert rig.ran == [DOWN, A, HOLD, B, UP]


def test_two_held_buttons_each_get_their_release():
    rig = Rig(TALK + OTHER)
    rig.press("KEY_VOICECOMMAND")
    rig.press("KEY_F5")
    rig.clock.advance(0.6)
    rig.release("KEY_VOICECOMMAND")
    rig.release("KEY_F5")
    assert rig.ran == [DOWN, A, HOLD, C, UP, D]


def test_letting_go_of_everything_finishes_a_hold_once():
    rig = Rig(TALK)
    rig.press("KEY_VOICECOMMAND")
    rig.clock.advance(0.6)
    rig.router.release_all()  # a new config, or the daemon stopping
    assert rig.ran == [DOWN, HOLD, UP]
    rig.release("KEY_VOICECOMMAND")  # the real release later: already done
    rig.router.release_all()
    assert rig.ran == [DOWN, HOLD, UP]


def test_letting_go_of_everything_before_the_hold_runs_nothing():
    rig = Rig(TALK)
    rig.press("KEY_VOICECOMMAND")
    rig.router.release_all()
    rig.clock.advance(1)
    rig.release("KEY_VOICECOMMAND")
    assert rig.ran == [DOWN]


def test_a_lost_release_still_finishes_the_hold_before_the_next_press():
    rig = Rig(TALK)
    rig.press("KEY_VOICECOMMAND")
    rig.clock.advance(0.6)
    rig.press("KEY_VOICECOMMAND")  # pressed again with no release in between
    assert rig.ran == [DOWN, HOLD, UP, DOWN]
    rig.release("KEY_VOICECOMMAND")
    assert rig.ran == [DOWN, HOLD, UP, DOWN, TAP]


def test_release_without_tap_lets_a_short_press_through_as_the_key():
    rig = Rig(NO_TAP)
    rig.press("KEY_VOICECOMMAND")
    rig.release("KEY_VOICECOMMAND")
    assert rig.ran == []
    assert len(rig.sink.events) == 2  # the key itself, pressed and released
    rig.press("KEY_VOICECOMMAND")
    rig.clock.advance(0.6)
    rig.release("KEY_VOICECOMMAND")
    assert rig.ran == [HOLD, UP]


def test_a_volume_key_with_a_release():
    rig = Rig(
        "[buttons.v]\nkey = 'KEY_VOLUMEUP'\nglobal = { hold = { cec = 'mute' }, release = { cec = 'as' } }"
    )
    rig.press("KEY_VOLUMEUP")
    rig.release("KEY_VOLUMEUP")
    assert rig.tv.volumes == [VolumeStep.UP]
    rig.press("KEY_VOLUMEUP")
    rig.clock.advance(0.6)
    rig.release("KEY_VOLUMEUP")
    assert rig.ran == [CecSpec("mute"), CecSpec("as")]
