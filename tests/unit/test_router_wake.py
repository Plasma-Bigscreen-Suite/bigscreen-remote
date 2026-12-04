import logging

from tests.unit.router_helpers import EV_REL, InputEvent, Rig, key, syn
from tests.unit.test_router_buttons import AS, BOTH, TAP


def test_gated_press_swallows_press_repeats_and_release():
    rig = Rig()
    rig.tv.gate_result = True
    rig.press("KEY_ENTER")
    rig.repeat("KEY_ENTER")
    rig.release("KEY_ENTER")
    assert rig.sink.events == []


def test_gated_volume_press_sends_no_volume():
    rig = Rig()
    rig.tv.gate_result = True
    rig.press("KEY_VOLUMEUP")
    rig.clock.advance(5)
    rig.release("KEY_VOLUMEUP")
    assert rig.tv.volumes == []


def test_gated_button_press_runs_no_action_even_on_release():
    rig = Rig(BOTH)
    rig.tv.gate_result = True
    rig.press("KEY_F5")
    rig.clock.advance(5)
    rig.release("KEY_F5")
    assert rig.ran == []


def test_gate_is_asked_once_per_press_not_per_repeat():
    rig = Rig()
    rig.press("KEY_ENTER")
    rig.repeat("KEY_ENTER")
    rig.repeat("KEY_ENTER")
    rig.release("KEY_ENTER")
    assert rig.tv.gate_calls == 1


def test_key_pressed_before_gate_closed_still_gets_its_release():
    rig = Rig()
    rig.press("KEY_ENTER")
    rig.tv.gate_result = True
    rig.repeat("KEY_ENTER")
    rig.release("KEY_ENTER")
    assert rig.sink.events == [key("KEY_ENTER", 1), key("KEY_ENTER", 2), key("KEY_ENTER", 0)]


def test_key_swallowed_then_gate_opens_before_release_stays_swallowed():
    rig = Rig(TAP)
    rig.tv.gate_result = True
    rig.press("KEY_ENTER")
    rig.tv.gate_result = False
    rig.repeat("KEY_ENTER")
    rig.release("KEY_ENTER")
    assert rig.sink.events == []
    rig.press("KEY_F5")
    assert rig.ran == [AS]


def test_pointer_motion_never_asks_the_gate():
    rig = Rig()
    rig.tv.gate_result = True
    motion = InputEvent("mouse", EV_REL, 0, 5)
    rig.send(motion, syn("mouse"))
    assert rig.tv.gate_calls == 0
    assert rig.sink.events == [motion, syn("mouse")]


def test_mouse_button_asks_the_gate():
    rig = Rig()
    rig.tv.gate_result = True
    rig.press("BTN_LEFT", "mouse")
    rig.release("BTN_LEFT", "mouse")
    assert rig.tv.gate_calls == 1
    assert rig.sink.events == []


def test_gate_exception_passes_the_key_through(caplog):
    rig = Rig()
    rig.tv.gate_error = RuntimeError("tv model broke")
    with caplog.at_level(logging.ERROR):
        rig.press("KEY_ENTER")
    assert rig.sink.events == [key("KEY_ENTER", 1)]
    assert "tv model broke" in caplog.text
