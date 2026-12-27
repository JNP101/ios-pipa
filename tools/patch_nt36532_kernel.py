#!/usr/bin/env python3
"""Binary-patch kernel.development.sweet.nop with the 3 NT36523/NT36532 protocol fixes."""
import struct

SRC = "xnu/out-upstream/xnu-kernel/kernel.development.sweet.nop"
DST = "xnu/out-upstream/xnu-kernel/kernel.development.sweet.nt36532"

VA_BASE = 0xfffffe0007529000
FILE_BASE = 0x525000

def va_to_off(va):
    return FILE_BASE + (va - VA_BASE)

def enc_bl(pc, target):
    imm26 = ((target - pc) >> 2) & 0x3ffffff
    return 0x94000000 | imm26

def enc_b(pc, target):
    imm26 = ((target - pc) >> 2) & 0x3ffffff
    return 0x14000000 | imm26

def emit_spi_write(va, page_b1, page_b2, addr_byte, data_bytes):
    """Emit ARM64 instructions to set NVT page and write data_bytes via _touch_spi_xfer."""
    SPI_XFER = 0xfffffe0007529fe4
    insns = []
    # Page buffer at [sp, #0xc0]: {0xff, page_b1, page_b2}
    def add(word):
        insns.append(word)
    # mov w8, #0xff
    add(0x52801fe8)
    # strb w8, [sp, #0xc0]
    add(0x390303e8)
    # mov w8, #page_b1
    add(0x52800008 | ((page_b1 & 0xffff) << 5))
    # strb w8, [sp, #0xc1]
    add(0x390307e8)
    # mov w8, #page_b2
    add(0x52800008 | ((page_b2 & 0xffff) << 5))
    # strb w8, [sp, #0xc2]
    add(0x39030be8)
    # add x0, sp, #0xc0
    add(0x910303e0)
    # sub x1, x29, #0xb0
    add(0xd102c3a1)
    # mov w2, #3
    add(0x52800062)
    # bl _touch_spi_xfer
    add(enc_bl(va + len(insns) * 4, SPI_XFER))

    # Data buffer at [sp, #0xc0]: {addr_byte, data_bytes...}
    pkt = [addr_byte] + list(data_bytes)
    for i, b in enumerate(pkt):
        add(0x52800008 | ((b & 0xffff) << 5))
        add(0x390303e8 | (i << 10))
    # add x0, sp, #0xc0
    add(0x910303e0)
    # sub x1, x29, #0xb0
    add(0xd102c3a1)
    # mov w2, #len(pkt)
    add(0x52800002 | ((len(pkt) & 0xffff) << 5))
    # bl _touch_spi_xfer
    add(enc_bl(va + len(insns) * 4, SPI_XFER))
    return insns

with open(SRC, "rb") as f:
    data = bytearray(f.read())

# Patch A: at 0xfffffe0007529aa4 (80 bytes available up to 0xfffffe0007529af4)
# Write 0x69 to NT36532 TX_AUTO_COPY_EN 0x1fc925 -> page (0x1fc925>>15)=0x3f, (0x1fc925>>7)&0xff=0x92, wr addr 0x80|(0x25)=0xa5
va_a = 0xfffffe0007529aa4
insns_a = emit_spi_write(va_a, 0x3f, 0x92, 0xa5, [0x69])
assert len(insns_a) * 4 <= 0x50, f"Patch A too big: {len(insns_a)*4}"
while len(insns_a) * 4 < 0x50:
    insns_a.append(0xd503201f)  # nop
data[va_to_off(va_a):va_to_off(va_a) + 0x50] = struct.pack(f"<{len(insns_a)}I", *insns_a)
print(f"Patch A (0x3f7e8 = 0x69): {len(insns_a)} insns at {va_a:#x}")

# Patch B: at 0xfffffe0007529b94: mov w0, #5 -> mov w0, #15 (15 ms after BOOT_RDY)
va_b = 0xfffffe0007529b94
assert struct.unpack_from("<I", data, va_to_off(va_b))[0] == 0x528000a0, "Unexpected insn at Patch B"
struct.pack_into("<I", data, va_to_off(va_b), 0x528001e0)  # mov w0, #15
print(f"Patch B (15ms delay): at {va_b:#x}")

# Patch C disabled temporarily so XNU prints reset state (0xa0) and 0x1FB5xx CRC flags.
print("Patch C: skipped (diagnostic CRC/reset-state readout enabled)")

# Patch D: remap NT36675's 0x3F1xx bootloader/CRC page ([0xff, 0x07, 0xe2])
# to NT36532's official pipa-t-oss 0x1FB5xx page ([0xff, 0x3f, 0x6a]).
# (0x1FB500 >> 15 = 0x3f, (0x1FB500 >> 7) & 0xff = 0x6a)
for va, expected, new_val, desc in [
    (0xfffffe0007529864, 0x5280fffb, 0x5287fffb, "mov w27, #0x3fff (page 0x1FB500)"),
    (0xfffffe000752986c, 0x52801c48, 0x52800d48, "mov w8, #0x6a (ILM page 0x1FB500)"),
    (0xfffffe0007529930, 0x52801c5a, 0x52800d5a, "mov w26, #0x6a (DLM/BOOT_RDY page 0x1FB500)"),
]:
    cur = struct.unpack_from("<I", data, va_to_off(va))[0]
    assert cur == expected, f"Unexpected insn at {va:#x}: {cur:#x} != {expected:#x}"
    struct.pack_into("<I", data, va_to_off(va), new_val)
    print(f"Patch D ({desc}): at {va:#x}")

# Patch E: remap NT36675's swrst_n8_addr 0x3F0FE ([0xff,0x07,0xe1], wr 0xfe)
# to NT36532's official pipa-t-oss swrst_sif_addr 0x1FB43E ([0xff,0x3f,0x68], wr 0xbe).
for va, expected, new_val, desc in [
    (0xfffffe00075292dc, 0x5280fff9, 0x5287fff9, "mov w25, #0x3fff (page 0x1FB43E)"),
    (0xfffffe0007529308, 0x528d3fc8, 0x528d37c8, "mov w8, #0x69be (wr 0x3e=0x69)"),
    (0xfffffe0007529314, 0x52801c28, 0x52800d08, "mov w8, #0x68 (page 0x1FB43E)"),
]:
    cur = struct.unpack_from("<I", data, va_to_off(va))[0]
    assert cur == expected, f"Unexpected insn at {va:#x}: {cur:#x} != {expected:#x}"
    struct.pack_into("<I", data, va_to_off(va), new_val)
    print(f"Patch E ({desc}): at {va:#x}")

with open(DST, "wb") as f:
    f.write(data)
print(f"Wrote {DST} ({len(data)} bytes)")
