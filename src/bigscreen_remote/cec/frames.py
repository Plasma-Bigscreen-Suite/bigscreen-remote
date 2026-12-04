"""CEC frames as cec-client writes them: hex bytes separated by colons."""

import re
from dataclasses import dataclass
from enum import IntEnum

TV = 0
AUDIO = 5
BROADCAST = 15

MAX_BYTES = 16
_FRAME = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2})*")


class FrameError(ValueError):
    """The text is not a CEC frame."""


class Opcode(IntEnum):
    FEATURE_ABORT = 0x00
    IMAGE_VIEW_ON = 0x04
    STANDBY = 0x36
    USER_CONTROL_PRESSED = 0x44
    USER_CONTROL_RELEASED = 0x45
    ROUTING_CHANGE = 0x80
    ACTIVE_SOURCE = 0x82
    REPORT_PHYSICAL_ADDRESS = 0x84
    REQUEST_ACTIVE_SOURCE = 0x85
    SET_STREAM_PATH = 0x86
    GIVE_POWER_STATUS = 0x8F
    REPORT_POWER_STATUS = 0x90


class UserControl(IntEnum):
    SELECT = 0x00
    UP = 0x01
    DOWN = 0x02
    LEFT = 0x03
    RIGHT = 0x04
    ROOT_MENU = 0x09
    EXIT = 0x0D
    VOLUME_UP = 0x41
    VOLUME_DOWN = 0x42
    MUTE = 0x43


@dataclass(frozen=True)
class Frame:
    initiator: int
    destination: int
    opcode: int | None
    params: bytes = b""

    @classmethod
    def parse(cls, text: str) -> "Frame":
        text = text.strip().lower()
        if not _FRAME.fullmatch(text):
            raise FrameError(f"invalid CEC frame {text!r}")
        data = bytes.fromhex(text.replace(":", ""))
        if len(data) > MAX_BYTES:
            raise FrameError(f"CEC frame longer than {MAX_BYTES} bytes")
        return cls(data[0] >> 4, data[0] & 0xF, data[1] if len(data) > 1 else None, data[2:])

    def encode(self) -> str:
        data = [self.initiator << 4 | self.destination]
        if self.opcode is not None:
            data += [self.opcode, *self.params]
        return ":".join(f"{byte:02x}" for byte in data)

    @property
    def broadcast(self) -> bool:
        return self.destination == BROADCAST
