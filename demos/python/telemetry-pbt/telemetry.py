"""Telemetry frame codec. See SPEC.md for the frame format."""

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
    body = struct.pack("<BBH", SYNC, r.channel, r.value)
    body += struct.pack(">I", r.timestamp)
    body += bytes([flags, 0, 0])
    return body + bytes([_checksum(body)])


def decode(frame: bytes) -> Reading:
    if frame[0] != SYNC:
        raise FrameError("bad sync byte")
    if len(frame) != FRAME_SIZE:
        raise FrameError(f"expected {FRAME_SIZE} bytes, got {len(frame)}")
    if _checksum(frame[:11]) != frame[11]:
        raise FrameError("bad checksum")

    channel = frame[1] & 0x0F
    (value,) = struct.unpack("<h", frame[2:4])
    (timestamp,) = struct.unpack("<I", frame[4:8])
    flags = frame[8]
    return Reading(
        channel=channel,
        value=value,
        timestamp=timestamp,
        saturated=bool(flags & 1),
        calibrated=bool(flags & 2),
    )
