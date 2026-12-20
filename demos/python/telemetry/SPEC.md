# Telemetry frame format (v1)

## Background

Every hardware-in-the-loop bench in the integration lab has a small sensor board clipped next to the unit under test. It measures things the unit can't report about itself, such as supply current, connector temperature and brake line pressure, and streams one frame per reading to the bench PC over a serial link, up to a thousand times a second.

On the PC, one Python module turns those frames into readings and back. The bench logger uses it to record every run, the nightly regression parser uses it to read the logs, and the replay tool uses it to feed recorded runs back to a bench. If the codec gets a field wrong, every tool downstream gets it wrong with it, quietly.

The codec was rewritten last month when the logger moved to a new framework. The old smoke tests still pass. Before the new board revision ships to all 40 benches, the lab lead wants it checked against this spec, not against what the old code happened to do.

## Format

A bench sensor sends one fixed-size frame per reading. Each frame is **12 bytes**.

| Offset | Size | Field | Rules |
|---|---|---|---|
| 0 | 1 | Sync | Always `0xA5` |
| 1 | 1 | Channel | Bits 0 to 3: channel number 0 to 15. Bits 4 to 7: reserved, sent as 0 |
| 2 | 2 | Value | Signed 16-bit integer, little-endian, range −32768 to 32767 |
| 4 | 4 | Timestamp | Unsigned 32-bit integer, **big-endian**, device clock ticks |
| 8 | 1 | Flags | Bit 0: saturated. Bit 1: calibrated. Bits 2 to 7: reserved, sent as 0 |
| 9 | 2 | Reserved | Sent as `00 00` |
| 11 | 1 | Checksum | Sum of bytes 0 to 10, modulo 256 |

## Functions

- `encode(reading) -> bytes` turns a `Reading(channel, value, timestamp, saturated, calibrated)` into a 12-byte frame.
- `decode(frame) -> Reading` turns a frame back into a `Reading`. If the frame is not a valid frame, it raises `FrameError`. It must never raise any other exception, whatever bytes it gets.

## Examples

Channel 3, value −2, timestamp 1000, calibrated:

```
A5 03 FE FF 00 00 03 E8 02 00 00 92
```

Channel 0, value 0, timestamp 0, no flags:

```
A5 00 00 00 00 00 00 00 00 00 00 A5
```
