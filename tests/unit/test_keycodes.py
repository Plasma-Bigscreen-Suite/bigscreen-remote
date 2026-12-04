import pytest

from bigscreen_remote import keycodes


def test_known_codes():
    assert keycodes.code("KEY_ENTER") == 28
    assert keycodes.code("KEY_UP") == 103
    assert keycodes.code("KEY_COMPOSE") == 127
    assert keycodes.code("KEY_VOLUMEUP") == 115
    assert keycodes.code("KEY_POWER") == 116
    assert keycodes.code("BTN_LEFT") == 0x110


def test_event_types():
    assert (keycodes.EV_SYN, keycodes.EV_KEY, keycodes.EV_REL, keycodes.EV_MSC) == (0, 1, 2, 4)


def test_round_trip_every_name():
    assert all(keycodes.code(keycodes.name(c)) == c for c in keycodes.CODES.values())


def test_unknown_name_raises():
    with pytest.raises(KeyError):
        keycodes.code("KEY_NOPE")


def test_unknown_code_is_hex():
    assert keycodes.name(0x2FF) == "0x2ff"
