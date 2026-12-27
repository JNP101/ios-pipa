#!/usr/bin/env python3
"""Decode the SWEET persistent console log (kernel patch 0047).

  pipa-log.py [--no-touch] AREA.bin [OUT.txt]

Use --no-touch with - for AREA.bin to filter SSH input before saving text.

AREA.bin is the last (1 + ring/4096) device blocks of the userdata
partition as read by tools/sweet-log-pull.sh: block 0 is the header
("SWEETLOG", u32 version, u32 ring size, u64 total bytes, u64 flush seq),
the ring follows. Byte n of the console stream is at ring offset n % size.
"""
import struct, sys

redact = sys.argv[1:2] == ["--no-touch"]
args = sys.argv[2:] if redact else sys.argv[1:]
if len(args) not in (1, 2):
    sys.exit("usage: pipa-log.py [--no-touch] AREA.bin [OUT.txt]")
data = sys.stdin.buffer.read() if args[0] == "-" else open(args[0], "rb").read()
if len(data) < 4096:
    sys.exit("incomplete log header")
magic, version, size, total, seq = struct.unpack_from('<8sIIQQ', data, 0)
if magic != b'SWEETLOG':
    sys.exit('no SWEETLOG header (log never flushed, or wrong area)')
if size == 0 or len(data) < 4096 + size:
    sys.exit("incomplete log ring")
ring = data[4096:4096 + size]
if total <= size:
    text = ring[:total]
else:
    start = total % size
    text = ring[start:] + ring[:start]
out = text.decode('utf-8', 'replace').replace('\r', '')
print(f'# version {version}, ring {size}, total {total} bytes, flush #{seq}'
      f'{" (wrapped: oldest bytes lost)" if total > size else ""}', file=sys.stderr)
if redact:
    import re
    # Drop both coordinate events and the controller's raw byte dumps.
    lines = out.splitlines(keepends=True)
    if total > size and lines:
        lines = lines[1:]  # wrapped tail can begin in the middle of a report
    out = "".join(line for line in lines if not re.search(
        r"SWEET HID: touch [0-9]|SWEET TOUCH: raw|(?:down|up) at [0-9]+,[0-9]+", line))
if len(args) > 1:
    with open(args[1], 'w') as dst:
        dst.write(out)
else:
    sys.stdout.write(out)
