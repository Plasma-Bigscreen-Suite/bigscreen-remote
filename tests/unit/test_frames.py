import pytest

from bigscreen_remote.cec.frames import AUDIO, BROADCAST, TV, Frame, FrameError, Opcode, UserControl


def test_parse_active_source():
    f = Frame.parse("1f:82:10:00")
    assert (f.initiator, f.destination, f.opcode, f.params) == (1, 15, 0x82, b"\x10\x00")
    assert f.broadcast


def test_parse_directed_frame_is_not_broadcast():
    assert not Frame.parse("01:90:01").broadcast


def test_parse_poll_has_no_opcode():
    f = Frame.parse("10")
    assert f.opcode is None
    assert f.params == b""


def test_encode_round_trip():
    assert Frame.parse("01:90:01").encode() == "01:90:01"


def test_encode_poll():
    assert Frame(1, 0, None).encode() == "10"


def test_encode_built_frame():
    assert Frame(1, TV, Opcode.USER_CONTROL_PRESSED, bytes([UserControl.VOLUME_UP])).encode() == "10:44:41"


@pytest.mark.parametrize("bad", ["", "zz", "1f:8", "1f:82:1g", "1f::82", "1ff:82", ":".join(["00"] * 17)])
def test_parse_rejects(bad):
    with pytest.raises(FrameError):
        Frame.parse(bad)


def test_parse_accepts_upper_case_and_spaces():
    assert Frame.parse(" 1F:82:10:00 ").opcode == 0x82


def test_addresses_and_codes():
    assert (TV, AUDIO, BROADCAST) == (0, 5, 15)
    assert Opcode.REPORT_POWER_STATUS == 0x90
    assert Opcode.GIVE_POWER_STATUS == 0x8F
    assert Opcode.FEATURE_ABORT == 0x00
    assert UserControl.EXIT == 0x0D
    assert UserControl.MUTE == 0x43
