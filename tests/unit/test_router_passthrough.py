import logging

from tests.unit.router_helpers import EV_MSC, EV_REL, InputEvent, Rig, key, syn


def test_press_repeat_release_are_forwarded_unchanged():
    rig = Rig()
    events = [key("KEY_UP", 1), syn(), key("KEY_UP", 2), syn(), key("KEY_UP", 0), syn()]
    rig.send(*events)
    assert rig.sink.events == events


def test_non_key_events_are_forwarded_verbatim():
    rig = Rig()
    events = [InputEvent("mouse", EV_REL, 0, -3), InputEvent("kbd", EV_MSC, 4, 0x70028), syn("mouse")]
    rig.send(*events)
    assert rig.sink.events == events


def test_release_without_press_is_forwarded():
    rig = Rig()
    rig.release("KEY_UP")
    assert rig.sink.events == [key("KEY_UP", 0)]


def test_repeat_without_press_is_forwarded():
    rig = Rig()
    rig.repeat("KEY_UP")
    assert rig.sink.events == [key("KEY_UP", 2)]


def test_release_all_releases_held_keys_once():
    rig = Rig()
    rig.press("KEY_UP")
    rig.router.release_all()
    assert rig.sink.events == [key("KEY_UP", 1), key("KEY_UP", 0), syn()]
    rig.router.release_all()
    assert len(rig.sink.events) == 3


def test_release_all_with_nothing_held_writes_nothing():
    rig = Rig()
    rig.press("KEY_UP")
    rig.release("KEY_UP")
    rig.router.release_all()
    assert rig.sink.events == [key("KEY_UP", 1), key("KEY_UP", 0)]


def test_real_release_after_release_all_is_dropped():
    rig = Rig()
    rig.press("KEY_UP")
    rig.router.release_all()
    rig.repeat("KEY_UP")
    rig.release("KEY_UP")
    assert rig.sink.events == [key("KEY_UP", 1), key("KEY_UP", 0), syn()]


def test_key_works_again_after_release_all_and_its_real_release():
    rig = Rig()
    rig.press("KEY_UP")
    rig.router.release_all()
    rig.release("KEY_UP")
    rig.press("KEY_UP")
    assert rig.sink.events[-1] == key("KEY_UP", 1)


def test_same_code_on_two_devices_is_tracked_separately():
    rig = Rig()
    rig.press("KEY_ENTER", "kbd")
    rig.press("KEY_ENTER", "consumer")
    rig.release("KEY_ENTER", "kbd")
    rig.router.release_all()
    assert rig.sink.events[-2:] == [key("KEY_ENTER", 0, "consumer"), syn("consumer")]
    assert rig.sink.events.count(key("KEY_ENTER", 0, "kbd")) == 1


def test_set_config_releases_held_keys():
    rig = Rig()
    rig.press("KEY_UP")
    rig.router.set_config(rig.router.config)
    assert rig.sink.events == [key("KEY_UP", 1), key("KEY_UP", 0), syn()]


def test_sink_error_does_not_break_later_events(caplog):
    rig = Rig()
    rig.sink.fail_next = OSError("device gone")
    with caplog.at_level(logging.WARNING):
        rig.press("KEY_UP")
    rig.release("KEY_UP")
    assert "device gone" in caplog.text
    assert rig.sink.events == [key("KEY_UP", 0)]


def test_sink_error_during_release_all_is_logged(caplog):
    rig = Rig()
    rig.press("KEY_UP")
    rig.sink.fail_next = OSError("device gone")
    with caplog.at_level(logging.WARNING):
        rig.router.release_all()
    assert "device gone" in caplog.text
