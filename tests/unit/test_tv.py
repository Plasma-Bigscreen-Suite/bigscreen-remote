import logging

from bigscreen_remote import keycodes
from bigscreen_remote.cec.frames import Frame
from bigscreen_remote.cec.tv import Power, Source, Tv
from bigscreen_remote.config import CecConfig, WakeConfig
from bigscreen_remote.ports import VolumeStep
from tests.fakes import FakeBus, FakeClock

K = keycodes.code


class Rig:
    def __init__(self, *, cec=None, wake=None, connected=True, start=True):
        self.bus = FakeBus(connected)
        self.clock = FakeClock()
        self.nav: list[tuple[int, bool]] = []
        self.changes = 0
        self.tv = Tv(
            self.bus,
            cec=cec or CecConfig(),
            wake=wake or WakeConfig(),
            clock=self.clock,
            on_nav_key=lambda code, down: self.nav.append((code, down)),
            on_change=self._changed,
        )
        if start:
            self.tv.start()

    def _changed(self):
        self.changes += 1

    def rx(self, *frames):
        for frame in frames:
            self.tv.on_frame(Frame.parse(frame), False)

    def tx(self, *frames):
        for frame in frames:
            self.tv.on_frame(Frame.parse(frame), True)

    def take(self):
        sent, self.bus.sent[:] = list(self.bus.sent), []
        return sent

    def known(self, power="00", source_self=True):
        """A TV whose state is known: this PC is logical address 1 at physical address 1.0.0.0."""
        self.tx("10:8f")
        self.rx(f"01:90:{power}")
        if source_self:
            self.tx("1f:82:10:00")
        else:
            self.rx("4f:82:20:00")
        self.take()
        return self


def test_initial_state_is_unknown_and_gate_passes():
    rig = Rig(start=False)
    assert (rig.tv.power, rig.tv.source) == (Power.UNKNOWN, Source.UNKNOWN)
    assert rig.tv.gate() is False


def test_start_polls_power():
    assert Rig().bus.sent == ["pow 0"]


def test_poll_repeats_every_poll_s():
    rig = Rig()
    rig.clock.advance(60)
    assert rig.bus.sent == ["pow 0"] * 3


def test_power_report_on_and_standby():
    rig = Rig()
    for param, power in (
        ("00", Power.ON),
        ("01", Power.STANDBY),
        ("02", Power.STANDBY),
        ("03", Power.STANDBY),
    ):
        rig.rx(f"01:90:{param}")
        assert rig.tv.power is power


def test_power_report_from_another_device_is_ignored():
    rig = Rig()
    rig.rx("51:90:00")
    assert rig.tv.power is Power.UNKNOWN


def test_malformed_power_report_is_ignored():
    rig = Rig()
    rig.rx("01:90", "01:90:07")
    assert rig.tv.power is Power.UNKNOWN


def test_own_address_is_learned_from_outgoing_frames_then_source_is_requested():
    rig = Rig()
    rig.tx("10:8f")
    rig.take()
    rig.clock.advance(30)
    assert rig.bus.sent == ["tx 10:8f", "tx 1f:85"]


def test_address_probes_teach_nothing():
    rig = Rig()
    rig.tx("11", "22")
    rig.take()
    rig.clock.advance(30)
    assert rig.bus.sent == ["pow 0"]


def test_own_physical_address_is_learned_from_its_report():
    rig = Rig()
    rig.tx("2f:84:30:00:01")
    rig.rx("0f:80:10:00:30:00")
    assert rig.tv.source is Source.SELF
    rig.rx("0f:86:10:00")
    assert rig.tv.source is Source.OTHER


def test_outgoing_broadcast_from_unregistered_address_teaches_nothing():
    rig = Rig()
    rig.tx("ff:85")
    rig.take()
    rig.clock.advance(30)
    assert rig.bus.sent == ["pow 0"]


def test_active_source_self_and_other():
    rig = Rig()
    rig.tx("1f:82:10:00")
    assert rig.tv.source is Source.SELF
    rig.rx("4f:82:20:00")
    assert rig.tv.source is Source.OTHER
    rig.rx("0f:82:10:00")
    assert rig.tv.source is Source.SELF


def test_routing_change_away_marks_other_and_back_marks_self():
    rig = Rig()
    rig.tx("1f:82:10:00")
    rig.rx("0f:80:10:00:20:00")
    assert rig.tv.source is Source.OTHER
    rig.rx("0f:80:20:00:10:00")
    assert rig.tv.source is Source.SELF


def test_set_stream_path():
    rig = Rig()
    rig.tx("1f:82:10:00")
    rig.rx("0f:86:30:00")
    assert rig.tv.source is Source.OTHER
    rig.rx("0f:86:10:00")
    assert rig.tv.source is Source.SELF


def test_routing_change_before_own_address_is_known_is_unknown():
    rig = Rig()
    rig.rx("0f:80:10:00:20:00")
    assert rig.tv.source is Source.UNKNOWN


def test_short_routing_frames_are_ignored():
    rig = Rig()
    rig.tx("1f:82:10:00")
    rig.rx("0f:80:10:00", "0f:86:30", "4f:82")
    assert rig.tv.source is Source.SELF


def test_standby_broadcast_from_the_tv_marks_standby():
    rig = Rig().known()
    rig.rx("0f:36")
    assert rig.tv.power is Power.STANDBY


def test_standby_sent_by_this_pc_marks_standby_at_once():
    for frame in ("10:36", "1f:36"):
        rig = Rig().known()
        rig.tx(frame)
        assert rig.tv.power is Power.STANDBY
        assert rig.tv.gate() is True


def test_standby_sent_to_another_device_changes_nothing():
    rig = Rig().known()
    rig.tx("15:36")
    assert rig.tv.power is Power.ON


def test_standby_from_another_device_is_ignored():
    rig = Rig().known()
    rig.rx("4f:36")
    assert rig.tv.power is Power.ON


def test_power_goes_unknown_after_three_missed_polls():
    rig = Rig().known(power="01")
    rig.clock.advance(89)
    assert rig.tv.power is Power.STANDBY
    rig.clock.advance(2)
    assert rig.tv.power is Power.UNKNOWN
    assert rig.tv.gate() is False


def test_source_does_not_go_stale_while_connected():
    rig = Rig().known(source_self=False)
    rig.clock.advance(3600)
    assert rig.tv.source is Source.OTHER


def test_bus_down_makes_everything_unknown_and_cancels_wake():
    rig = Rig().known(power="01")
    assert rig.tv.gate() is True
    rig.bus.connected = False
    rig.tv.on_bus_state(False)
    assert (rig.tv.power, rig.tv.source, rig.tv.waking, rig.tv.connected) == (
        Power.UNKNOWN,
        Source.UNKNOWN,
        False,
        False,
    )
    assert rig.tv.gate() is False
    rig.take()
    rig.clock.advance(10)
    assert rig.bus.sent == []


def test_bus_up_polls_at_once():
    rig = Rig(connected=False)
    assert rig.bus.sent == []
    rig.bus.connected = True
    rig.tv.on_bus_state(True)
    assert rig.bus.sent == ["pow 0"]


def test_gate_when_standby_sends_on_and_as_and_swallows():
    rig = Rig().known(power="01")
    assert rig.tv.gate() is True
    assert rig.bus.sent == ["on 0", "as"]
    assert rig.tv.waking


def test_gate_during_wake_swallows_without_resending():
    rig = Rig().known(power="01")
    rig.tv.gate()
    rig.take()
    assert rig.tv.gate() is True
    assert rig.bus.sent == []


def test_wake_reasserts_active_source_at_2s_and_6s_and_polls_every_second():
    rig = Rig().known(power="01")
    rig.tv.gate()
    rig.take()
    rig.clock.advance(1.9)
    assert rig.take() == ["tx 10:8f"]
    rig.clock.advance(0.2)
    assert sorted(rig.take()) == ["as", "tx 10:8f"]
    rig.clock.advance(3.8)
    assert "as" not in rig.take()
    rig.clock.advance(0.2)
    assert "as" in rig.take()


def test_wake_ends_when_tv_reports_on_and_self():
    rig = Rig().known(power="01")
    rig.tv.gate()
    rig.tx("10:04", "1f:82:10:00")
    assert rig.tv.waking
    rig.rx("01:90:02")
    assert rig.tv.waking
    rig.rx("01:90:00")
    assert not rig.tv.waking
    assert rig.tv.gate() is False
    rig.take()
    rig.clock.advance(20)
    # The input is still claimed again at 2 s and 6 s (a soundbar may take it back), but the
    # once-a-second power checks of the wake have stopped.
    assert rig.bus.sent == ["as", "as"]


def test_wake_times_out_after_15s_and_gate_passes():
    rig = Rig().known(power="01")
    rig.tv.gate()
    rig.clock.advance(14.9)
    assert rig.tv.waking
    assert rig.tv.gate() is True
    rig.clock.advance(0.2)
    assert not rig.tv.waking


def test_after_a_timed_out_wake_the_next_press_tries_again():
    rig = Rig().known(power="01")
    rig.tv.gate()
    rig.clock.advance(16)
    rig.rx("01:90:01")
    rig.take()
    assert rig.tv.gate() is True
    assert rig.bus.sent == ["on 0", "as"]


def test_gate_when_on_other_input_sends_as_and_swallows_once():
    rig = Rig().known(source_self=False)
    assert rig.tv.gate() is True
    assert rig.bus.sent == ["as"]
    assert not rig.tv.waking
    rig.tx("1f:82:10:00")
    assert rig.tv.gate() is False


def test_gate_other_input_twice_without_reply_swallows_again_but_rate_limits_as():
    rig = Rig().known(source_self=False)
    assert rig.tv.gate() is True
    rig.clock.advance(0.5)
    assert rig.tv.gate() is True
    assert rig.bus.sent == ["as"]
    rig.clock.advance(0.6)
    assert rig.tv.gate() is True
    assert rig.bus.sent == ["as", "as"]


def test_gate_when_on_and_self_passes():
    rig = Rig().known()
    assert rig.tv.gate() is False
    assert rig.bus.sent == []


def test_gate_when_on_and_source_unknown_passes():
    rig = Rig()
    rig.rx("01:90:00")
    rig.take()
    assert rig.tv.gate() is False
    assert rig.bus.sent == []


def test_gate_when_power_went_stale_queries_with_a_raw_frame():
    rig = Rig().known()
    rig.clock.advance(95)
    rig.take()
    assert rig.tv.gate() is False
    assert rig.bus.sent == ["tx 10:8f"]


def test_gate_when_unknown_passes_and_queries_at_most_once_a_second():
    rig = Rig()
    rig.take()
    assert rig.tv.gate() is False
    assert rig.tv.gate() is False
    assert rig.bus.sent == ["pow 0"]
    rig.clock.advance(1.1)
    rig.tv.gate()
    assert rig.bus.sent == ["pow 0", "pow 0"]


def test_gate_when_wake_disabled_always_passes():
    rig = Rig(wake=WakeConfig(enabled=False)).known(power="01")
    assert rig.tv.gate() is False
    assert rig.bus.sent == []


def test_volume_tv_target():
    rig = Rig(cec=CecConfig(volume_target="tv")).known()
    rig.tv.volume(VolumeStep.UP)
    rig.tv.volume(VolumeStep.DOWN)
    rig.tv.volume(VolumeStep.MUTE)
    assert rig.bus.sent == [
        "tx 10:44:41",
        "tx 10:45",
        "tx 10:44:42",
        "tx 10:45",
        "tx 10:44:43",
        "tx 10:45",
    ]


def test_volume_audio_target():
    rig = Rig(cec=CecConfig(volume_target="audio")).known()
    rig.tv.volume(VolumeStep.UP)
    assert rig.bus.sent == ["tx 15:44:41", "tx 15:45"]


def test_volume_auto_switches_to_audio_after_feature_abort_from_tv():
    rig = Rig().known()
    rig.tv.volume(VolumeStep.UP)
    assert rig.take() == ["tx 10:44:41", "tx 10:45"]
    rig.rx("01:00:44:00")
    rig.tv.volume(VolumeStep.UP)
    assert rig.take() == ["tx 15:44:41", "tx 15:45"]


def test_feature_abort_for_another_opcode_or_from_another_device_changes_nothing():
    rig = Rig().known()
    rig.rx("01:00:8f:00", "51:00:44:00", "01:00")
    rig.tv.volume(VolumeStep.UP)
    assert rig.take() == ["tx 10:44:41", "tx 10:45"]


def test_feature_abort_does_not_move_a_fixed_tv_target():
    rig = Rig(cec=CecConfig(volume_target="tv")).known()
    rig.rx("01:00:44:00")
    rig.tv.volume(VolumeStep.UP)
    assert rig.take() == ["tx 10:44:41", "tx 10:45"]


def test_volume_before_address_known_uses_named_command():
    rig = Rig()
    rig.take()
    rig.tv.volume(VolumeStep.UP)
    rig.tv.volume(VolumeStep.DOWN)
    rig.tv.volume(VolumeStep.MUTE)
    assert rig.bus.sent == ["volup", "voldown", "mute"]


def test_volume_when_bus_down_is_dropped_and_logged(caplog):
    rig = Rig(connected=False)
    with caplog.at_level(logging.WARNING):
        rig.tv.volume(VolumeStep.UP)
    assert rig.bus.sent == []
    assert "Volume up dropped" in caplog.text


def test_nav_key_pressed_and_released():
    rig = Rig().known()
    rig.rx("01:44:01")
    assert rig.nav == [(K("KEY_UP"), True)]
    rig.rx("01:45")
    assert rig.nav == [(K("KEY_UP"), True), (K("KEY_UP"), False)]
    rig.clock.advance(5)
    assert len(rig.nav) == 2


def test_nav_key_before_own_address_is_known_is_accepted_when_directed():
    rig = Rig()
    rig.rx("01:44:00")
    assert rig.nav == [(K("KEY_ENTER"), True)]


def test_nav_key_not_addressed_to_us_is_ignored():
    rig = Rig().known()
    rig.rx("05:44:01", "0f:44:01", "05:45")
    assert rig.nav == []


def test_nav_unmapped_code_is_ignored():
    rig = Rig().known()
    rig.rx("01:44:41", "01:44")
    assert rig.nav == []


def test_nav_disabled():
    rig = Rig(cec=CecConfig(navigation_enabled=False)).known()
    rig.rx("01:44:01", "01:45")
    assert rig.nav == []


def test_nav_press_without_release_is_released_after_500ms():
    rig = Rig().known()
    rig.rx("01:44:01")
    rig.clock.advance(0.49)
    assert len(rig.nav) == 1
    rig.clock.advance(0.02)
    assert rig.nav == [(K("KEY_UP"), True), (K("KEY_UP"), False)]


def test_nav_repeated_press_keeps_the_key_down():
    rig = Rig().known()
    rig.rx("01:44:01")
    rig.clock.advance(0.3)
    rig.rx("01:44:01")
    rig.clock.advance(0.3)
    assert rig.nav == [(K("KEY_UP"), True)]
    rig.clock.advance(0.3)
    assert rig.nav == [(K("KEY_UP"), True), (K("KEY_UP"), False)]


def test_nav_new_key_releases_the_old_one_first():
    rig = Rig().known()
    rig.rx("01:44:01", "01:44:02")
    assert rig.nav == [(K("KEY_UP"), True), (K("KEY_UP"), False), (K("KEY_DOWN"), True)]


def test_nav_release_with_nothing_down_is_ignored():
    rig = Rig().known()
    rig.rx("01:45")
    assert rig.nav == []


def test_bus_down_releases_a_held_nav_key():
    rig = Rig().known()
    rig.rx("01:44:01")
    rig.tv.on_bus_state(False)
    assert rig.nav == [(K("KEY_UP"), True), (K("KEY_UP"), False)]


def test_reclaim_sends_as_on_the_schedule():
    rig = Rig().known()
    rig.tv.reclaim((2, 4, 8))
    for moment in (2, 6, 14):
        rig.clock.advance(moment - rig.clock.time - 0.1)
        assert "as" not in rig.take()
        rig.clock.advance(0.2)
        assert "as" in rig.take()


def test_a_new_reclaim_replaces_the_old_one():
    rig = Rig().known()
    rig.tv.reclaim((2,))
    rig.tv.reclaim((3,))
    rig.clock.advance(2.5)
    assert "as" not in rig.take()
    rig.clock.advance(1)
    assert "as" in rig.take()


def test_power_on_standby_and_active_source_commands():
    rig = Rig().known()
    rig.tv.power_on()
    rig.tv.make_active_source()
    rig.tv.standby()
    rig.tv.send("tx 1f:36")
    assert rig.bus.sent == ["on 0", "as", "standby 0", "tx 1f:36"]


def test_on_change_fires_only_when_state_changes():
    rig = Rig()
    rig.rx("01:90:00")
    assert rig.changes == 1
    rig.rx("01:90:00")
    assert rig.changes == 1
    rig.rx("0f:36")
    assert rig.changes == 2
    rig.clock.advance(120)
    assert rig.changes == 3


def test_on_change_exception_is_logged(caplog):
    rig = Rig()
    rig.tv.on_change = lambda: (_ for _ in ()).throw(RuntimeError("listener broke"))
    with caplog.at_level(logging.ERROR):
        rig.rx("01:90:00")
    assert "listener broke" in caplog.text
    assert rig.tv.power is Power.ON


def test_stop_cancels_timers():
    rig = Rig().known(power="01")
    rig.tv.gate()
    rig.tv.reclaim((2,))
    rig.rx("01:44:01")
    rig.tv.stop()
    assert rig.clock.pending == 0
    assert rig.nav[-1] == (K("KEY_UP"), False)


def test_set_config_applies_new_poll_and_target():
    rig = Rig().known()
    rig.tv.set_config(CecConfig(poll_s=5, volume_target="audio"), WakeConfig(enabled=False))
    rig.take()
    rig.clock.advance(5)
    assert rig.take() == ["tx 10:8f", "tx 1f:85"]
    rig.tv.volume(VolumeStep.UP)
    assert rig.take() == ["tx 15:44:41", "tx 15:45"]
    rig.rx("01:90:01")
    assert rig.tv.gate() is False


def test_a_session_recorded_on_the_tv_is_understood():
    # cec-client 6.0.2 on the TV PC: a TV, this PC as Recorder 1 at 3.1.0.0, an audio system.
    from pathlib import Path

    from bigscreen_remote.cec.client import parse_line

    text = (Path(__file__).parent.parent / "fixtures" / "cec" / "tv-safe-session.txt").read_text()
    traffic = [line for line in text.splitlines() if line.startswith("TRAFFIC")]
    rig = Rig()
    for line in traffic:
        parsed = parse_line(line)
        assert parsed is not None, line
        rig.tv.on_frame(*parsed)
    assert len(traffic) == 109
    assert rig.tv.power is Power.ON
    assert rig.tv.source is Source.SELF
    assert rig.tv._address == 1
    assert rig.tv._physical == bytes([0x31, 0x00])
