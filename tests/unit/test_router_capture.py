from tests.unit.router_helpers import EV_REL, InputEvent, Rig

TAP = "[buttons.a]\nkey = 'KEY_F5'\nglobal = { tap = { cec = 'as' } }"


def capturing(text=""):
    rig = Rig(text)
    rig.seen = []
    rig.router.capture(rig.seen.append)
    return rig


def test_the_next_press_is_reported_by_name_and_swallowed_with_its_release():
    rig = capturing()
    rig.press("KEY_F7")
    rig.repeat("KEY_F7")
    rig.release("KEY_F7")
    assert rig.seen == ["KEY_F7"]
    assert rig.sink.events == []


def test_only_one_press_is_captured():
    rig = capturing()
    rig.press("KEY_F7")
    rig.release("KEY_F7")
    rig.press("KEY_F8")
    assert rig.seen == ["KEY_F7"]
    assert len(rig.sink.events) == 1


def test_a_captured_button_or_volume_key_does_not_act():
    rig = capturing(TAP)
    rig.press("KEY_F5")
    rig.release("KEY_F5")
    rig.router.capture(rig.seen.append)
    rig.press("KEY_VOLUMEUP")
    rig.release("KEY_VOLUMEUP")
    assert rig.seen == ["KEY_F5", "KEY_VOLUMEUP"]
    assert (rig.ran, rig.tv.volumes) == ([], [])


def test_capture_comes_before_the_wake_gate():
    rig = capturing()
    rig.tv.gate_result = True
    rig.press("KEY_F7")
    assert rig.seen == ["KEY_F7"]
    assert rig.tv.gate_calls == 0


def test_cancel_capture_goes_back_to_normal():
    rig = capturing()
    rig.router.cancel_capture()
    rig.press("KEY_F7")
    assert rig.seen == []
    assert len(rig.sink.events) == 1


def test_a_release_or_movement_does_not_end_the_capture():
    rig = capturing()
    rig.release("KEY_F6")
    rig.send(InputEvent("mouse", EV_REL, 0, 3))
    rig.press("KEY_F7")
    assert rig.seen == ["KEY_F7"]


def test_a_failing_listener_does_not_break_the_router(caplog):
    rig = Rig()

    def boom(name):
        raise RuntimeError("listener broke")

    rig.router.capture(boom)
    rig.press("KEY_F7")
    rig.release("KEY_F7")
    rig.press("KEY_F8")
    assert "listener broke" in caplog.text
    assert len(rig.sink.events) == 1
