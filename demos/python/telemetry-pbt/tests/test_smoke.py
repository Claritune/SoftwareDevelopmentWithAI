"""Hand-written example tests. All of them pass on the buggy codec."""

from telemetry import Reading, decode, encode


def test_round_trip_typical_reading():
    r = Reading(channel=3, value=200, timestamp=0, calibrated=True)
    assert decode(encode(r)) == r


def test_spec_example_encodes():
    assert encode(Reading(0, 0, 0)) == bytes.fromhex("A500000000000000000000A5")


def test_frame_is_12_bytes():
    assert len(encode(Reading(15, 1234, 0, saturated=True))) == 12
