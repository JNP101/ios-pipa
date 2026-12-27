#!/usr/bin/env python3
"""Preflight a Pad 6 AW88261 ACF on stdin. No hardware access or profile dumps.

Pipe the firmware file identified by pipa-audio-check.sh to this tool.
Layout reference: Linux sound/soc/codecs/aw88395/aw88395_data_type.h,
struct aw_cfg_hdr and struct aw_cfg_dde (version 1).
"""
import struct
import sys

CHANNELS = ("PR", "SL", "PL", "SR")
PROFILES = {0: "Music", 7: "Mmi", 10: "Receiver"}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def parse_acf(data):
    check(len(data) == 5232, "unexpected pipa ACF length")
    check(struct.unpack_from("<I", data)[0] == 0x0A15F908, "invalid ACF tag")
    size, count, start, version = struct.unpack_from("<4I", data, 52)
    check((version, start, count, size) == (1, 80, 16, 1024), "unsupported ACF table")
    entries = {}
    end = start + size
    for i in range(count):
        kind, name, channel, bus, addr, profile, typ, length, offset, _ = struct.unpack_from(
            "<I16s4H4I", data, start + 64 * i)
        check(kind == 2 and name.split(b"\0")[0] == b"aw88261", "wrong amplifier")
        check(bus == addr == 65535 and channel < 4, "invalid channel binding")
        check(offset == end and 0 < length <= len(data) - offset, "invalid section bounds")
        end += length
        section = data[offset:end]
        if typ == 10:
            check(length == 156, "unexpected monitor section")
            continue
        check(typ == 4 and profile in PROFILES and length == 292, "unsupported profile")
        check((channel, profile) not in entries, "duplicate profile")
        checksum, fmt, tag, rev, payload = struct.unpack_from("<5I", section)
        check(sum(section[4:]) == checksum, "register section checksum mismatch")
        check((fmt, tag, rev, payload) == (0x01000000, 0, 1, length - 60), "invalid header")
        check(struct.unpack_from("<2I", section, 32) == (2, 2), "unexpected register width")
        n, = struct.unpack_from("<I", section, 60)
        check(n * 4 == length - 64, "invalid register count")
        regs = dict(struct.iter_unpack("<HH", section[64:]))
        check(len(regs) == n and max(regs) <= 255, "invalid register list")
        entries[channel, profile] = regs
    check(len(entries) == 12 and end == len(data), "profile set incomplete")
    return entries


if __name__ == "__main__":
    try:
        entries = parse_acf(sys.stdin.buffer.read(5233))
        for profile, label in PROFILES.items():
            banks = [entries[i, profile] for i in range(4)]
            check(all(b.keys() == banks[0].keys() for b in banks), "channel layouts differ")
            differing = sum(len({b[r] for b in banks}) > 1 for r in banks[0])
            print(f"{label} {','.join(CHANNELS)} registers per channel={len(banks[0])} "
                  f"channel-specific={differing}")
    except ValueError as error:
        sys.exit(str(error))
