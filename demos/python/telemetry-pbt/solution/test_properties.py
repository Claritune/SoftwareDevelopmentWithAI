"""Reference properties for the telemetry codec, derived from SPEC.md.

This is what the agent is expected to produce during the demo. Run against
the buggy codec:      pytest solution/test_properties.py
Run against the fix:  CODEC=fixed pytest solution/test_properties.py
"""

import importlib
import os
import struct

from hypothesis import event, example, given, settings
from hypothesis import strategies as st

codec = importlib.import_module(
    "solution.telemetry_fixed" if os.environ.get("CODEC") == "fixed" else "telemetry"
)
Reading, FrameError, encode, decode = codec.Reading, codec.FrameError, codec.encode, codec.decode

settings.register_profile("demo", derandomize=True, database=None, report_multiple_bugs=False)
settings.load_profile("demo")

# ── Where to search ──────────────────────────────────────

# Every reading the spec allows.
readings = st.builds(
    Reading,
    channel=st.integers(0, 15),
    value=st.integers(-32768, 32767),
    timestamp=st.integers(0, 2**32 - 1),
    saturated=st.booleans(),
    calibrated=st.booleans(),
)


@st.composite
def frames_that_pass_the_checks(draw):
    """12 random bytes, then a correct sync byte and checksum.

    Random bytes almost never have a valid sync byte AND checksum
    (1 in 65,536), so a plain st.binary() search only exercises the
    rejection path. This builds frames that reach the parsing code.
    """
    body = bytearray(draw(st.binary(min_size=11, max_size=11)))
    body[0] = 0xA5
    return bytes(body) + bytes([sum(body) % 256])


# ── What must always be true ─────────────────────────────


@given(readings)
def test_round_trip(r):
    """Spec: decode(encode(r)) gives back exactly r."""
    assert decode(encode(r)) == r


@given(readings)
def test_frame_layout(r):
    """Spec: 12 bytes, sync first, timestamp big-endian at offset 4."""
    frame = encode(r)
    assert len(frame) == 12 and frame[0] == 0xA5
    assert struct.unpack(">I", frame[4:8])[0] == r.timestamp


@given(st.binary(max_size=20))
def test_garbage_never_crashes(data):
    """Spec: decode raises FrameError and nothing else, whatever bytes it gets."""
    try:
        decode(data)
        event("decoded")
    except FrameError:
        event("rejected")


@given(frames_that_pass_the_checks())
def test_decoded_frames_re_encode_identically(frame):
    """A frame that decodes must re-encode to the same bytes.

    Otherwise decode accepted something encode would never send.
    """
    try:
        r = decode(frame)
    except FrameError:
        return
    assert encode(r) == frame


def test_spec_examples():
    """The two examples in SPEC.md, as fixed cases."""
    assert decode(bytes.fromhex("A503FEFF000003E802000092")) == Reading(3, -2, 1000, calibrated=True)
    assert encode(Reading(0, 0, 0)) == bytes.fromhex("A500000000000000000000A5")
