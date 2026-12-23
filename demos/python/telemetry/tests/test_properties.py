"""Property-based tests for the telemetry frame codec derived from SPEC.md."""

import struct

import pytest
from hypothesis import event, example, given, strategies as st

from telemetry import FrameError, Reading, decode, encode


def spec_pack(r: Reading) -> bytes:
    """Build the 12-byte frame defined by SPEC.md."""
    flags = (1 if r.saturated else 0) | (2 if r.calibrated else 0)
    body = (
        bytes([0xA5, r.channel])
        + struct.pack("<h", r.value)
        + struct.pack(">I", r.timestamp)
        + bytes([flags, 0x00, 0x00])
    )
    checksum = sum(body) % 256
    return body + bytes([checksum])


def with_valid_checksum(frame: bytearray) -> bytes:
    frame[11] = sum(frame[:11]) % 256
    return bytes(frame)


@st.composite
def valid_readings(draw) -> Reading:
    return Reading(
        channel=draw(st.integers(0, 15)),
        value=draw(st.integers(-32768, 32767)),
        timestamp=draw(st.integers(0, 2**32 - 1)),
        saturated=draw(st.booleans()),
        calibrated=draw(st.booleans()),
    )


@st.composite
def valid_spec_frames(draw) -> tuple[Reading, bytes]:
    reading = draw(valid_readings())
    return reading, spec_pack(reading)


@st.composite
def single_byte_corrupted_frames(draw) -> bytes:
    _, frame = draw(valid_spec_frames())
    idx = draw(st.integers(0, 11))
    delta = draw(st.integers(1, 255))
    mutated = bytearray(frame)
    mutated[idx] = (mutated[idx] + delta) % 256
    return bytes(mutated)


@st.composite
def bad_sync_valid_checksum_frames(draw) -> bytes:
    _, frame = draw(valid_spec_frames())
    bad_sync = draw(st.one_of(st.integers(0, 0xA4), st.integers(0xA6, 0xFF)))
    mutated = bytearray(frame)
    mutated[0] = bad_sync
    return with_valid_checksum(mutated)


@st.composite
def nonzero_channel_reserved_bits_frames(draw) -> bytes:
    _, frame = draw(valid_spec_frames())
    high_nibble = draw(st.integers(1, 15))
    mutated = bytearray(frame)
    mutated[1] = (high_nibble << 4) | (mutated[1] & 0x0F)
    return with_valid_checksum(mutated)


@st.composite
def nonzero_flags_reserved_bits_frames(draw) -> bytes:
    _, frame = draw(valid_spec_frames())
    high_bits = draw(st.integers(1, 63))
    mutated = bytearray(frame)
    mutated[8] = (high_bits << 2) | (mutated[8] & 0x03)
    return with_valid_checksum(mutated)


@st.composite
def nonzero_reserved_bytes_frames(draw) -> bytes:
    _, frame = draw(valid_spec_frames())
    res = draw(st.integers(1, 0xFFFF)).to_bytes(2, "big")
    mutated = bytearray(frame)
    mutated[9:11] = res
    return with_valid_checksum(mutated)


@example(Reading(channel=0, value=0, timestamp=1, saturated=False, calibrated=False))
@example(Reading(channel=0, value=-1, timestamp=0, saturated=False, calibrated=False))
@given(valid_readings())
def test_round_trip(reading: Reading):
    """decode(encode(r)) == r for every valid Reading."""
    assert decode(encode(reading)) == reading


@example(Reading(channel=0, value=-1, timestamp=0, saturated=False, calibrated=False))
@given(valid_readings())
def test_encode_matches_spec_wire_format(reading: Reading):
    """encode(r) produces the exact 12-byte wire format specified in SPEC.md."""
    frame = encode(reading)
    assert isinstance(frame, bytes)
    assert len(frame) == 12
    assert frame == spec_pack(reading)


@example(
    (
        Reading(channel=0, value=0, timestamp=1, saturated=False, calibrated=False),
        b"\xa5\x00\x00\x00\x00\x00\x00\x01\x00\x00\x00\xa6",
    )
)
@given(valid_spec_frames())
def test_decode_matches_spec_wire_format(pair: tuple[Reading, bytes]):
    """decode(frame) recovers the exact Reading for any valid spec frame."""
    expected, frame = pair
    decoded = decode(frame)
    assert decoded == expected
    assert encode(decoded) == frame


@example(b"")
@given(st.binary())
def test_decode_arbitrary_bytes_never_crashes(data: bytes):
    """decode(any bytes) either returns a valid Reading or raises FrameError."""
    try:
        reading = decode(data)
    except FrameError:
        event("rejected with FrameError")
        return

    event("accepted as Reading")
    assert isinstance(reading, Reading)
    assert 0 <= reading.channel <= 15
    assert -32768 <= reading.value <= 32767
    assert 0 <= reading.timestamp <= 2**32 - 1
    assert isinstance(reading.saturated, bool)
    assert isinstance(reading.calibrated, bool)


@example(b"")
@given(st.one_of(st.binary(max_size=11), st.binary(min_size=13)))
def test_decode_rejects_wrong_length(data: bytes):
    """Any frame whose length is not 12 bytes must raise FrameError."""
    with pytest.raises(FrameError):
        decode(data)


@given(bad_sync_valid_checksum_frames())
def test_decode_rejects_bad_sync(frame: bytes):
    """A 12-byte frame with valid checksum but sync != 0xA5 must raise FrameError."""
    with pytest.raises(FrameError):
        decode(frame)


@given(single_byte_corrupted_frames())
def test_decode_rejects_corrupted_checksum(frame: bytes):
    """Mutating any single byte of a valid frame invalidates checksum and must raise FrameError."""
    with pytest.raises(FrameError):
        decode(frame)


@example(b"\xa5\x10\x00\x00\x00\x00\x00\x00\x00\x00\x00\xb5")
@given(nonzero_channel_reserved_bits_frames())
def test_decode_nonzero_channel_reserved_bits(frame: bytes):
    """Valid sync & checksum, but non-zero reserved bits 4..7 in channel byte."""
    with pytest.raises(FrameError):
        decode(frame)


@example(b"\xa5\x00\x00\x00\x00\x00\x00\x00\x04\x00\x00\xa9")
@given(nonzero_flags_reserved_bits_frames())
def test_decode_nonzero_flags_reserved_bits(frame: bytes):
    """Valid sync & checksum, but non-zero reserved bits 2..7 in flags byte."""
    with pytest.raises(FrameError):
        decode(frame)


@example(b"\xa5\x00\x00\x00\x00\x00\x00\x00\x00\x00\x01\xa6")
@given(nonzero_reserved_bytes_frames())
def test_decode_nonzero_reserved_bytes(frame: bytes):
    """Valid sync & checksum, but non-zero reserved bytes 9..10."""
    with pytest.raises(FrameError):
        decode(frame)
