"""Telemetry frame codec, fixed after the demo. See SPEC.md.

Changes:
  - encode packs the value as signed int16 ("<h"), so negative values work
  - decode reads the timestamp big-endian, as the spec says
  - decode checks the length first and never raises anything but FrameError
  - HUMAN DECISION: reserved bits must be 0, otherwise the frame is rejected
"""

import struct
from dataclasses import dataclass

SYNC = 0xA5
FRAME_SIZE = 12


class FrameError(ValueError):
    """The bytes are not a valid telemetry frame."""


@dataclass(frozen=True)
class Reading:
    channel: int
    value: int
    timestamp: int
    saturated: bool = False
    calibrated: bool = False


def _checksum(body: bytes) -> int:
    return sum(body) % 256


def encode(r: Reading) -> bytes:
    flags = (1 if r.saturated else 0) | (2 if r.calibrated else 0)
    body = struct.pack("<BBh", SYNC, r.channel, r.value)
    body += struct.pack(">I", r.timestamp)
    body += bytes([flags, 0, 0])
    return body + bytes([_checksum(body)])


def decode(frame: bytes) -> Reading:
    if len(frame) != FRAME_SIZE:
        raise FrameError(f"expected {FRAME_SIZE} bytes, got {len(frame)}")
    if frame[0] != SYNC:
        raise FrameError("bad sync byte")
    if _checksum(frame[:11]) != frame[11]:
        raise FrameError("bad checksum")
    if frame[1] & 0xF0 or frame[8] & 0xFC or frame[9] or frame[10]:
        raise FrameError("reserved bits set")

    (value,) = struct.unpack("<h", frame[2:4])
    (timestamp,) = struct.unpack(">I", frame[4:8])
    flags = frame[8]
    return Reading(
        channel=frame[1],
        value=value,
        timestamp=timestamp,
        saturated=bool(flags & 1),
        calibrated=bool(flags & 2),
    )
