import logging

from bigscreen_remote.ports import VolumeStep
from tests.unit.router_helpers import Rig, key

UP, DOWN, MUTE = VolumeStep.UP, VolumeStep.DOWN, VolumeStep.MUTE


def test_volume_key_is_never_forwarded():
    rig = Rig()
    rig.press("KEY_VOLUMEUP")
    rig.repeat("KEY_VOLUMEUP")
    rig.release("KEY_VOLUMEUP")
    assert rig.sink.events == []


def test_press_sends_one_step():
    rig = Rig()
    rig.press("KEY_VOLUMEDOWN")
    assert rig.tv.volumes == [DOWN]


def test_ramp_starts_after_delay_then_repeats():
    rig = Rig()
    rig.press("KEY_VOLUMEUP")
    rig.clock.advance(0.399)
    assert len(rig.tv.volumes) == 1
    rig.clock.advance(0.001)
    assert len(rig.tv.volumes) == 2
    rig.clock.advance(0.3)
    assert len(rig.tv.volumes) == 3
    rig.clock.advance(0.3)
    assert rig.tv.volumes == [UP] * 4


def test_ramp_uses_the_configured_timing():
    rig = Rig("[timing]\nramp_delay_ms = 100\nramp_period_ms = 50")
    rig.press("KEY_VOLUMEUP")
    rig.clock.advance(0.2)
    assert len(rig.tv.volumes) == 4


def test_release_stops_the_ramp():
    rig = Rig()
    rig.press("KEY_VOLUMEUP")
    rig.clock.advance(0.5)
    rig.release("KEY_VOLUMEUP")
    rig.clock.advance(5)
    assert len(rig.tv.volumes) == 2
    assert rig.clock.pending == 0


def test_kernel_repeat_events_are_ignored():
    rig = Rig()
    rig.press("KEY_VOLUMEUP")
    rig.repeat("KEY_VOLUMEUP")
    assert len(rig.tv.volumes) == 1


def test_mute_is_one_step_and_never_ramps():
    rig = Rig()
    rig.press("KEY_MUTE")
    rig.clock.advance(5)
    assert rig.tv.volumes == [MUTE]


def test_up_and_down_held_together_ramp_independently():
    rig = Rig()
    rig.press("KEY_VOLUMEUP")
    rig.press("KEY_VOLUMEDOWN")
    rig.clock.advance(0.4)
    rig.release("KEY_VOLUMEUP")
    rig.clock.advance(0.3)
    assert rig.tv.volumes == [UP, DOWN, UP, DOWN, DOWN]


def test_release_all_stops_the_ramp():
    rig = Rig()
    rig.press("KEY_VOLUMEUP")
    rig.router.release_all()
    rig.clock.advance(5)
    rig.release("KEY_VOLUMEUP")
    assert rig.tv.volumes == [UP]
    assert rig.sink.events == []


def test_volume_while_another_key_is_held():
    rig = Rig()
    rig.press("KEY_RIGHT")
    rig.press("KEY_VOLUMEUP")
    rig.clock.advance(0.4)
    rig.repeat("KEY_RIGHT")
    rig.release("KEY_VOLUMEUP")
    rig.release("KEY_RIGHT")
    assert rig.tv.volumes == [UP, UP]
    assert rig.sink.events == [key("KEY_RIGHT", 1), key("KEY_RIGHT", 2), key("KEY_RIGHT", 0)]


def test_custom_volume_keys_from_config():
    rig = Rig("[volume]\nup = 'KEY_F1'")
    rig.press("KEY_F1")
    rig.press("KEY_VOLUMEUP")
    assert rig.tv.volumes == [UP]
    assert rig.sink.events == [key("KEY_VOLUMEUP", 1)]


def test_re_press_without_release_restarts_the_ramp():
    rig = Rig()
    rig.press("KEY_VOLUMEUP")
    rig.clock.advance(0.3)
    rig.press("KEY_VOLUMEUP")
    rig.clock.advance(0.3)
    assert len(rig.tv.volumes) == 2
    rig.release("KEY_VOLUMEUP")
    assert rig.clock.pending == 0


def test_tv_error_is_logged_and_the_ramp_goes_on(caplog):
    rig = Rig()
    rig.tv.volume = lambda step: (_ for _ in ()).throw(RuntimeError("no adapter"))
    with caplog.at_level(logging.ERROR):
        rig.press("KEY_VOLUMEUP")
    assert "no adapter" in caplog.text
    assert rig.clock.pending == 1
