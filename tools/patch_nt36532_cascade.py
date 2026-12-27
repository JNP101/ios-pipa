#!/usr/bin/env python3
"""Compile and inject pipa-t-oss NT36532 cascade _nvt_download() into a copy
of xnu/out-patched/xnu-kernel/kernel.development.sweet (no CI rebuild needed).
"""
import os
import struct
import subprocess
import tempfile

SRC = "xnu/out-patched/xnu-kernel/kernel.development.sweet"
DST = "xnu/out-patched/xnu-kernel/kernel.development.sweet.cascade"

TEXT_EXEC_VM = 0xfffffe0007320000
TEXT_EXEC_FOFF = 0x31c000
NVT_DOWNLOAD_VA = 0xfffffe0007528fac
CAVE_VA = 0xfffffe0007c0da00
CAVE_END_VA = 0xfffffe0007c0ff00
PARSE_PATCH_VA = 0xfffffe0007528c74
PARSE_RESUME_VA = 0xfffffe0007528ca8
PARSE_STUB_VA = 0xfffffe0007c0f000


def va_to_off(va: int) -> int:
    assert TEXT_EXEC_VM <= va < 0xfffffe0007c10000
    return TEXT_EXEC_FOFF + (va - TEXT_EXEC_VM)


C_SRC = r"""
typedef unsigned char uint8_t;
typedef unsigned int uint32_t;
typedef unsigned long long uint64_t;
typedef unsigned long size_t;
#define NULL ((void *)0)

/* Existing XNU symbols in kernel.development.sweet (run 51579340798) */
extern int SecureDTLookupEntry(void *start, const char *name, void **node);
extern int SecureDTGetProperty(void *node, const char *name, const void **val, unsigned int *size);
extern int touch_spi_xfer(const uint8_t *tx, uint8_t *rx, size_t len);
extern void clock_interval_to_deadline(uint32_t interval, uint32_t scale, uint64_t *deadline);
extern int assert_wait_deadline(void *event, int interruptible, uint64_t deadline);
extern int thread_block(void *cont);
extern int xnu_printf_arr(const char *fmt, const uint64_t *args, int nargs);

/* Existing BSS globals in sweet_touch.c */
#define ST_EVBUF_ADDR    ((volatile uint32_t *)0xfffffe0008196728ULL)
#define ST_WAIT_EVENT    ((void *)0xfffffe0008196790ULL)
#define NVT_NPARTS_ADDR  ((volatile uint32_t *)0xfffffe0008196794ULL)
#define NVT_PARTS_ADDR   ((struct nvt_part *)0xfffffe0008196798ULL)
#define NVT_CHUNK_ADDR   ((uint8_t *)0xfffffe0008196998ULL)

/* Official MiCode/Xiaomi_Kernel_OpenSource pipa-t-oss NT36532 cascade memory map */
#define NVT_SWRST_SIF_ADDR       0x1fb43eu
#define NVT_ENB_CASC_ADDR        0x1fb12cu
#define NVT_BOOT_RDY_ADDR        0x1fb50du
#define NVT_ILM_DES_ADDR         0x1fb528u
#define NVT_ILM_LENGTH_ADDR      0x1fb518u
#define NVT_G_ILM_CHECKSUM_ADDR  0x1fb500u
#define NVT_DLM_DES_ADDR         0x1fb52cu
#define NVT_DLM_LENGTH_ADDR      0x1fb530u
#define NVT_G_DLM_CHECKSUM_ADDR  0x1fb504u
#define NVT_R_ILM_CHECKSUM_ADDR  0x1fb520u
#define NVT_R_DLM_CHECKSUM_ADDR  0x1fb524u
#define NVT_BLD_ILM_DLM_CRC_ADDR 0x1fb533u
#define NVT_DMA_CRC_FLAG_ADDR    0x1fb534u
#define NVT_CRC_ERR_FLAG_ADDR    0x1fb535u
#define NVT_TX_AUTO_COPY_EN      0x1fc925u

#define NVT_EVENT_MAP_HOST_CMD       0x50u
#define NVT_EVENT_MAP_RESET_COMPLETE 0x60u
#define NVT_RESET_STATE_INIT         0xa0u
#define NVT_RESET_STATE_MAX          0xafu
#define NVT_FW_CHUNK                 4096u
#define NVT_MAX_PARTITIONS           32u
#define NVT_SPI_WRITE(a)             (((a) & 0x7fu) | 0x80u)
#define NVT_SPI_READ(a)              ((a) & 0x7fu)

struct nvt_part {
    uint32_t sram, size, bin, crc;
};

#define LOG0(fmt) xnu_printf_arr(fmt, NULL, 0)
#define LOG(fmt, ...) do { \
    const uint64_t _a[] = { __VA_ARGS__ }; \
    xnu_printf_arr(fmt, _a, (int)(sizeof(_a) / sizeof(_a[0]))); \
} while (0)

static void
wait_ms(uint32_t ms)
{
    uint64_t dl = 0;
    clock_interval_to_deadline(ms, 1000000u, &dl);
    (void)assert_wait_deadline(ST_WAIT_EVENT, 0, dl);
    (void)thread_block(NULL);
}

static uint32_t
u32_le(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static int
nvt_write_buf(const uint8_t *tx, size_t len)
{
    uint8_t rx[16];
    if (len <= sizeof(rx))
        return touch_spi_xfer(tx, rx, len);
    return touch_spi_xfer(tx, NULL, len);
}

static int
nvt_set_page(uint32_t addr)
{
    uint8_t tx[3] = { 0xffu, (uint8_t)(addr >> 15), (uint8_t)(addr >> 7) };
    return nvt_write_buf(tx, 3);
}

static int
nvt_write_addr(uint32_t addr, uint8_t val)
{
    if (nvt_set_page(addr))
        return -1;
    uint8_t tx[2] = { (uint8_t)NVT_SPI_WRITE(addr), val };
    return nvt_write_buf(tx, 2);
}

static int
nvt_write_le(uint32_t addr, uint32_t val, unsigned n)
{
    uint8_t tx[5] = {
        (uint8_t)NVT_SPI_WRITE(addr),
        (uint8_t)val,
        (uint8_t)(val >> 8),
        (uint8_t)(val >> 16),
        (uint8_t)(val >> 24),
    };
    return nvt_write_buf(tx, 1 + n);
}

static int
nvt_read_bytes(uint32_t addr, uint8_t *out, unsigned len)
{
    uint8_t tx[16];
    uint8_t rx[16];
    if (len + 2 > sizeof(tx))
        return -1;
    for (unsigned i = 0; i < len + 2; ++i) {
        tx[i] = 0;
        rx[i] = 0;
    }
    if (nvt_set_page(addr))
        return -1;
    tx[0] = (uint8_t)NVT_SPI_READ(addr);
    if (touch_spi_xfer(tx, rx, len + 2))
        return -1;
    for (unsigned i = 0; i < len; ++i)
        out[i] = rx[2 + i];
    return 0;
}

static uint32_t
nvt_read_u32(uint32_t addr)
{
    uint8_t b[4] = { 0, 0, 0, 0 };
    if (nvt_read_bytes(addr, b, 4))
        return 0;
    return u32_le(b);
}

static uint8_t
nvt_read_u8(uint32_t addr)
{
    uint8_t b = 0;
    if (nvt_read_bytes(addr, &b, 1))
        return 0xffu;
    return b;
}

static int
nvt_write_sram(const uint8_t *fw, uint32_t sram, uint32_t size, uint32_t bin)
{
    uint8_t *chunk = NVT_CHUNK_ADDR;
    while (size) {
        uint32_t len = size < NVT_FW_CHUNK ? size : NVT_FW_CHUNK;
        if (nvt_set_page(sram))
            return -1;
        chunk[0] = (uint8_t)NVT_SPI_WRITE(sram);
        for (uint32_t i = 0; i < len; ++i)
            chunk[1 + i] = fw[bin + i];
        if (touch_spi_xfer(chunk, NULL, 1 + len))
            return -1;
        sram += len;
        bin += len;
        size -= len;
    }
    return 0;
}

static void
nvt_set_crc_bank(uint32_t des, uint32_t sram, uint32_t len_addr, uint32_t size,
                 uint32_t gcrc_addr, uint32_t crc)
{
    (void)nvt_set_page(des);
    (void)nvt_write_le(des, sram & 0xffffffu, 3);
    (void)nvt_write_le(len_addr, size & 0x1ffffu, 3);
    (void)nvt_write_le(gcrc_addr, crc, 4);
}

static size_t
nvt_fw_need_size(const uint8_t *fw, size_t size)
{
    for (size_t i = size / 4096u; i > 0; --i) {
        const uint8_t *e = fw + i * 4096u - 3u;
        if ((e[0] == 'N' && e[1] == 'V' && e[2] == 'T') ||
            (e[0] == 'M' && e[1] == 'O' && e[2] == 'D'))
            return i * 4096u;
    }
    return 0;
}

static bool
nvt_parse_header_cascade(const uint8_t *fw, size_t size, unsigned *out_cascade)
{
    struct nvt_part *parts = NVT_PARTS_ADDR;
    uint32_t end = u32_le(fw);
    unsigned cascade = (fw[0x20] & 0x02u) >> 1;
    unsigned info = 0;
    uint32_t limit = cascade ? (end / 2u) : end;
    for (uint32_t pos = 0x30u; pos < limit; pos += 0x10u)
        info++;
    if (cascade)
        info++;
    unsigned ovly = (fw[0x28] & 0x10u) ? (fw[0x28] & 0x0fu) : 0;
    unsigned nparts = 2u + ovly + info;
    *out_cascade = cascade;
    *NVT_NPARTS_ADDR = nparts;
    if (nparts > NVT_MAX_PARTITIONS) {
        LOG("SWEET TOUCH: fw has %u partitions (max %u)\n",
            (uint64_t)nparts, (uint64_t)NVT_MAX_PARTITIONS);
        return false;
    }
    unsigned find_bin_header = 0;
    for (unsigned i = 0; i < nparts; ++i) {
        struct nvt_part *p = &parts[i];
        if (i < 2u) {
            p->bin = u32_le(fw + 12u * i);
            p->sram = u32_le(fw + 4u + 12u * i);
            p->size = u32_le(fw + 8u + 12u * i);
            p->crc = u32_le(fw + 0x18u + 4u * i);
        } else if (i < 2u + info) {
            uint32_t pos = 0x30u + 0x10u * (i - 2u);
            if (find_bin_header && cascade)
                pos = end - 0x10u;
            if (pos + 16u > size)
                return false;
            p->sram = u32_le(fw + pos);
            p->size = u32_le(fw + pos + 4u);
            p->bin = u32_le(fw + pos + 8u);
            p->crc = u32_le(fw + pos + 12u);
            if (p->bin < end && p->size != 0)
                find_bin_header = 1;
        } else {
            uint32_t pos = parts[1].bin + 0x10u * (i - 2u - info);
            if (pos + 16u > size)
                return false;
            p->sram = u32_le(fw + pos);
            p->size = u32_le(fw + pos + 4u);
            p->bin = u32_le(fw + pos + 8u);
            p->crc = u32_le(fw + pos + 12u);
        }
        if ((uint64_t)p->bin + (uint64_t)p->size > (uint64_t)size) {
            LOG("SWEET TOUCH: fw partition %u (bin %#x size %#x) beyond %#x\n",
                (uint64_t)i, (uint64_t)p->bin, (uint64_t)p->size, (uint64_t)size);
            return false;
        }
        if (p->size != 0) {
            LOG("SWEET TOUCH: part[%u] sram=%#x size=%#x bin=%#x crc=%#x\n",
                (uint64_t)i, (uint64_t)p->sram, (uint64_t)p->size,
                (uint64_t)p->bin, (uint64_t)p->crc);
        }
    }
    LOG("SWEET TOUCH: fw casc=%u %u parts (ovly %u info %u), ILM %#x+%#x DLM %#x+%#x\n",
        (uint64_t)cascade, (uint64_t)nparts, (uint64_t)ovly, (uint64_t)info,
        (uint64_t)parts[0].sram, (uint64_t)parts[0].size,
        (uint64_t)parts[1].sram, (uint64_t)parts[1].size);
    return true;
}

__attribute__((section(".text.entry")))
bool
nvt_download_cascade(void)
{
    const void *prop = NULL;
    unsigned int size = 0;
    void *node = NULL;

    if (SecureDTLookupEntry(NULL, "/sweet-touch", &node) != 1 ||
        SecureDTGetProperty(node, "firmware", &prop, &size) != 1 || size < 0x1000u) {
        LOG0("SWEET TOUCH: no /sweet-touch firmware in ADT\n");
        return false;
    }
    const uint8_t *fw = (const uint8_t *)prop;
    size_t need = nvt_fw_need_size(fw, size);
    if (!need) {
        LOG("SWEET TOUCH: fw (%u bytes) has no NVT/MOD end flag\n", (uint64_t)size);
        return false;
    }
    uint8_t ver = fw[need - 4096u], bar = fw[need - 4096u + 1u];
    const char *bad = (ver + bar == 0xffu) ? "" : ", BAD";
    LOG("SWEET TOUCH: fw %u bytes, image %#x, version %#x (bar %#x%s)\n",
        (uint64_t)size, (uint64_t)need, (uint64_t)ver, (uint64_t)bar, (uint64_t)bad);

    unsigned cascade = 0;
    if (ver + bar != 0xffu || !nvt_parse_header_cascade(fw, size, &cascade))
        return false;

    struct nvt_part *parts = NVT_PARTS_ADDR;
    unsigned nparts = *NVT_NPARTS_ADDR;
    uint32_t evbuf = *ST_EVBUF_ADDR;

    for (unsigned attempt = 1; attempt <= 3; ++attempt) {
        /* 1. nvt_bootloader_reset() (SPI_RD_FAST_ADDR == 0 on pipa) */
        (void)nvt_write_addr(NVT_SWRST_SIF_ADDR, 0x69u);
        wait_ms(5);

        uint8_t enb_casc = nvt_read_u8(NVT_ENB_CASC_ADDR);

        /* 2. nvt_set_bld_hw_crc() BEFORE writing firmware */
        nvt_set_crc_bank(NVT_ILM_DES_ADDR, parts[0].sram, NVT_ILM_LENGTH_ADDR,
                         parts[0].size, NVT_G_ILM_CHECKSUM_ADDR, parts[0].crc);
        nvt_set_crc_bank(NVT_DLM_DES_ADDR, parts[1].sram, NVT_DLM_LENGTH_ADDR,
                         parts[1].size, NVT_G_DLM_CHECKSUM_ADDR, parts[1].crc);

        uint32_t gi_pre = nvt_read_u32(NVT_G_ILM_CHECKSUM_ADDR);
        uint32_t gd_pre = nvt_read_u32(NVT_G_DLM_CHECKSUM_ADDR);

        /* 3. nvt_tx_auto_copy_mode(): CHECK_TX_AUTO_COPY_EN writes 0x56 */
        uint8_t ac_pre = 0xffu, ac_post = 0xffu;
        unsigned ac_iters = 0;
        if (cascade) {
            (void)nvt_write_addr(NVT_TX_AUTO_COPY_EN, 0x56u);
            ac_pre = nvt_read_u8(NVT_TX_AUTO_COPY_EN);
        }

        /* 4. nvt_write_firmware() */
        bool ok = true;
        for (unsigned i = 0; i < nparts && ok; ++i) {
            if (!parts[i].size)
                continue;
            uint32_t w = parts[i].size + 1u;
            if (parts[i].bin + w > size)
                w = size - parts[i].bin;
            ok = !nvt_write_sram(fw, parts[i].sram, w, parts[i].bin);
        }
        if (!ok) {
            LOG("SWEET TOUCH: fw SRAM write failed (attempt %u)\n", (uint64_t)attempt);
            continue;
        }

        /* 5. nvt_wait_auto_copy(): poll 0x1FC925 == 0x00 (max 200 ms) */
        if (cascade) {
            for (ac_iters = 0; ac_iters < 200u; ++ac_iters) {
                ac_post = nvt_read_u8(NVT_TX_AUTO_COPY_EN);
                if (ac_post == 0x00u)
                    break;
                wait_ms(1);
            }
        }
        uint32_t gd_mid = nvt_read_u32(NVT_G_DLM_CHECKSUM_ADDR);

        /* 6. nvt_fw_crc_enable() (pipa-t-oss: NO 0x1FB536 |= 0x80) */
        (void)nvt_set_page(evbuf);
        uint8_t clr[7] = { (uint8_t)NVT_SPI_WRITE(NVT_EVENT_MAP_RESET_COMPLETE), 0, 0, 0, 0, 0, 0 };
        (void)nvt_write_buf(clr, 7);
        uint8_t cmd[3] = { (uint8_t)NVT_SPI_WRITE(NVT_EVENT_MAP_HOST_CMD), 0xaeu, 0x00u };
        (void)nvt_write_buf(cmd, 3);

        /* 7. nvt_boot_ready() */
        (void)nvt_write_addr(NVT_BOOT_RDY_ADDR, 1u);
        wait_ms(5);

        /* 8. nvt_check_fw_reset_state(0xA0) */
        uint8_t state[5] = { 0, 0, 0, 0, 0 };
        for (unsigned t = 0; t <= 20u; ++t) {
            (void)nvt_read_bytes(evbuf | NVT_EVENT_MAP_RESET_COMPLETE, state, 5);
            if (state[0] >= NVT_RESET_STATE_INIT && state[0] <= NVT_RESET_STATE_MAX) {
                LOG("SWEET TOUCH: fw running, reset state %#x (attempt %u) enb=%#x ac=%#x->%#x(%u) gd=%#x/%#x\n",
                    (uint64_t)state[0], (uint64_t)attempt, (uint64_t)enb_casc,
                    (uint64_t)ac_pre, (uint64_t)ac_post, (uint64_t)ac_iters,
                    (uint64_t)gd_pre, (uint64_t)gd_mid);
                return true;
            }
            wait_ms(10);
        }

        uint8_t crcflag = nvt_read_u8(NVT_BLD_ILM_DLM_CRC_ADDR);
        uint8_t dmaflag = nvt_read_u8(NVT_DMA_CRC_FLAG_ADDR);
        uint8_t crcerr  = nvt_read_u8(NVT_CRC_ERR_FLAG_ADDR);
        uint32_t gi = nvt_read_u32(NVT_G_ILM_CHECKSUM_ADDR);
        uint32_t ri = nvt_read_u32(NVT_R_ILM_CHECKSUM_ADDR);
        uint32_t gd = nvt_read_u32(NVT_G_DLM_CHECKSUM_ADDR);
        uint32_t rd = nvt_read_u32(NVT_R_DLM_CHECKSUM_ADDR);
        LOG("SWEET TOUCH: diag a%u enb=%#x ac=%#x->%#x(%u) gi_pre=%#x gd_pre=%#x gd_mid=%#x dma=%#x err=%#x\n",
            (uint64_t)attempt, (uint64_t)enb_casc, (uint64_t)ac_pre, (uint64_t)ac_post,
            (uint64_t)ac_iters, (uint64_t)gi_pre, (uint64_t)gd_pre, (uint64_t)gd_mid,
            (uint64_t)dmaflag, (uint64_t)crcerr);
        LOG("SWEET TOUCH: fw not running (attempt %u): state %02x %02x %02x %02x %02x crc-flag %#x ilm %#x/%#x/%#x dlm %#x/%#x/%#x\n",
            (uint64_t)attempt,
            (uint64_t)state[0], (uint64_t)state[1], (uint64_t)state[2],
            (uint64_t)state[3], (uint64_t)state[4], (uint64_t)crcflag,
            (uint64_t)parts[0].crc, (uint64_t)gi, (uint64_t)ri,
            (uint64_t)parts[1].crc, (uint64_t)gd, (uint64_t)rd);
    }
    return false;
}
"""

ASM_HELPER = r"""
.text
.align 2
.global xnu_printf_arr
/* int xnu_printf_arr(const char *fmt, const uint64_t *args, int nargs)
 * Adapts AAPCS64 call to Darwin arm64 variadic printf (variadic args on stack).
 */
xnu_printf_arr:
    stp x29, x30, [sp, #-32]!
    mov x29, sp
    stp x19, x20, [sp, #16]
    mov x19, sp
    /* Allocate 16-byte aligned stack slot area: ((nargs + 1) & ~1) * 8 */
    add w9, w2, #1
    and w9, w9, #-2
    lsl x10, x9, #3
    sub sp, sp, x10
    cbz w2, 2f
    mov w11, #0
1:
    ldr x12, [x1, x11, lsl #3]
    str x12, [sp, x11, lsl #3]
    add w11, w11, #1
    cmp w11, w2
    b.lo 1b
2:
    bl xnu_printf_real
    mov sp, x19
    ldp x19, x20, [sp, #16]
    ldp x29, x30, [sp], #32
    ret
"""

LINKER_LD = f"""
ENTRY(nvt_download_cascade)
SECTIONS
{{
    . = {CAVE_VA:#x};
    .text : {{
        *(.text.entry)
        *(.text .text.*)
    }}
    .rodata : ALIGN(8) {{
        *(.rodata .rodata.*)
    }}
    /DISCARD/ : {{
        *(.comment .eh_frame .note.*)
    }}
}}
PROVIDE(SecureDTLookupEntry = 0xfffffe0007afc0d0);
PROVIDE(SecureDTGetProperty = 0xfffffe0007afc478);
PROVIDE(touch_spi_xfer = 0xfffffe000752a020);
PROVIDE(clock_interval_to_deadline = 0xfffffe000735b868);
PROVIDE(assert_wait_deadline = 0xfffffe0007391fb0);
PROVIDE(thread_block = 0xfffffe00073926a4);
PROVIDE(xnu_printf_real = 0xfffffe0007385a84);
"""


def main():
    with tempfile.TemporaryDirectory() as td:
        c_path = os.path.join(td, "cascade.c")
        s_path = os.path.join(td, "helper.S")
        ld_path = os.path.join(td, "link.ld")
        co_path = os.path.join(td, "cascade.o")
        so_path = os.path.join(td, "helper.o")
        elf_path = os.path.join(td, "cascade.elf")
        bin_path = os.path.join(td, "cascade.bin")

        with open(c_path, "w") as f:
            f.write(C_SRC)
        with open(s_path, "w") as f:
            f.write(ASM_HELPER)
        with open(ld_path, "w") as f:
            f.write(LINKER_LD)

        cflags = [
            "aarch64-linux-gnu-gcc",
            "-O2",
            "-ffreestanding",
            "-fno-builtin",
            "-fno-stack-protector",
            "-fno-pic",
            "-fno-pie",
            "-fno-jump-tables",
            "-fno-tree-loop-distribute-patterns",
            "-ffixed-x18",
            "-mgeneral-regs-only",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-c",
        ]
        subprocess.check_call(cflags + [c_path, "-o", co_path])
        subprocess.check_call(["aarch64-linux-gnu-gcc", "-c", s_path, "-o", so_path])
        subprocess.check_call([
            "aarch64-linux-gnu-ld",
            "-T", ld_path,
            "-nostdlib",
            "--no-relax",
            co_path, so_path,
            "-o", elf_path,
        ])
        nm_out = subprocess.check_output(["aarch64-linux-gnu-nm", "-u", elf_path]).decode().strip()
        assert nm_out == "", f"Undefined symbols: {nm_out}"
        subprocess.check_call(["aarch64-linux-gnu-objcopy", "-O", "binary", elf_path, bin_path])

        with open(bin_path, "rb") as f:
            blob = f.read()
        max_len = CAVE_END_VA - CAVE_VA
        print(f"Compiled cascade blob: {len(blob)} bytes (max {max_len})")
        assert len(blob) <= max_len, f"Blob too large: {len(blob)} > {max_len}"

        # Sanity-check entry symbol address == CAVE_VA
        syms = subprocess.check_output(["aarch64-linux-gnu-nm", elf_path]).decode()
        for line in syms.splitlines():
            if line.endswith(" nvt_download_cascade"):
                addr = int(line.split()[0], 16)
                assert addr == CAVE_VA, f"Entry at {addr:#x} != {CAVE_VA:#x}"

        # Sanity-check no x18 references in generated disassembly
        dis = subprocess.check_output(["aarch64-linux-gnu-objdump", "-d", elf_path]).decode()
        for line in dis.splitlines():
            if "\tx18" in line or ", x18" in line or "[x18" in line or "w18" in line:
                raise RuntimeError(f"Unexpected x18 usage: {line}")

        with open(SRC, "rb") as f:
            data = bytearray(f.read())

        cave_off = va_to_off(CAVE_VA)
        assert all(b == 0 for b in data[cave_off:cave_off + len(blob)]), "Code cave not empty!"
        data[cave_off:cave_off + len(blob)] = blob

        # Replace first insn of _nvt_download (sub sp, sp, #0x1d0 = 0xd10743ff) with b CAVE_VA
        entry_off = va_to_off(NVT_DOWNLOAD_VA)
        cur = struct.unpack_from("<I", data, entry_off)[0]
        assert cur == 0xd10743ff, f"Unexpected insn at _nvt_download: {cur:#x}"
        imm26 = ((CAVE_VA - NVT_DOWNLOAD_VA) >> 2) & 0x3ffffff
        struct.pack_into("<I", data, entry_off, 0x14000000 | imm26)

        # Patch touch_parse_report() inlined in _touch_thread (0xfffffe0007528c74..a4):
        # decode NT36532 16-bit super-resolution coordinates (18000x28800, N=10)
        # and scale to SweetHIDTouch's 1080x2400 space:
        #   x = min(((p[1]<<8)|p[2]) * 3 / 50, 1079)
        #   y = min(((p[3]<<8)|p[4]) / 12, 2399)
        parse_s = os.path.join(td, "parse_stub.S")
        parse_o = os.path.join(td, "parse_stub.o")
        parse_elf = os.path.join(td, "parse_stub.elf")
        parse_bin = os.path.join(td, "parse_stub.bin")
        with open(parse_s, "w") as f:
            f.write(f"""
.text
.align 2
.global parse_stub
parse_stub:
    ldrb w9, [x8, #1]
    ldrb w10, [x8, #2]
    orr  w9, w10, w9, lsl #8     /* x16 = (p[1]<<8)|p[2], 0..17999 */
    ldrb w10, [x8, #3]
    ldrb w11, [x8, #4]
    orr  w10, w11, w10, lsl #8   /* y16 = (p[3]<<8)|p[4], 0..28799 */
    add  w9, w9, w9, lsl #1      /* x16 * 3 */
    mov  w11, #50
    udiv w9, w9, w11             /* 0..1079 */
    mov  w11, #1079
    cmp  w9, w11
    csel w2, w9, w11, lo
    mov  w11, #12
    udiv w8, w10, w11            /* 0..2399 */
    mov  w9, #2399
    cmp  w8, w9
    csel w3, w8, w9, lo
    b    parse_resume
""")
        subprocess.check_call(["aarch64-linux-gnu-gcc", "-c", parse_s, "-o", parse_o])
        subprocess.check_call([
            "aarch64-linux-gnu-ld", f"-Ttext={PARSE_STUB_VA:#x}",
            f"--defsym=parse_resume={PARSE_RESUME_VA:#x}",
            "-nostdlib", "--no-relax", parse_o, "-o", parse_elf,
        ])
        subprocess.check_call(["aarch64-linux-gnu-objcopy", "-O", "binary", parse_elf, parse_bin])
        with open(parse_bin, "rb") as f:
            pblob = f.read()
        pstub_off = va_to_off(PARSE_STUB_VA)
        assert all(b == 0 for b in data[pstub_off:pstub_off + len(pblob)]), "Parse stub cave not empty!"
        data[pstub_off:pstub_off + len(pblob)] = pblob

        ppatch_off = va_to_off(PARSE_PATCH_VA)
        cur_p = struct.unpack_from("<I", data, ppatch_off)[0]
        assert cur_p == 0x39400509, f"Unexpected insn at parse patch: {cur_p:#x}"
        pimm26 = ((PARSE_STUB_VA - PARSE_PATCH_VA) >> 2) & 0x3ffffff
        struct.pack_into("<I", data, ppatch_off, 0x14000000 | pimm26)
        for i in range(1, 13):
            struct.pack_into("<I", data, ppatch_off + i * 4, 0xd503201f)  # nop

        with open(DST, "wb") as f:
            f.write(data)
        print(f"Wrote {DST} ({len(data)} bytes)")
        print(f"Entry branch: {NVT_DOWNLOAD_VA:#x} -> {CAVE_VA:#x} (insn {0x14000000 | imm26:#010x})")
        print(f"Parse stub: {len(pblob)} bytes at {PARSE_STUB_VA:#x}, branch {PARSE_PATCH_VA:#x} -> {PARSE_STUB_VA:#x}")


if __name__ == "__main__":
    main()
