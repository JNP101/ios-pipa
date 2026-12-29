# ios-pipa

**iPadOS 16.7.16 (`20H392`) on the Xiaomi Pad 6 (`pipa`, Snapdragon 870 / SM8250-AC)**

Apple's open-source XNU kernel (`xnu-8796`, macOS 13.5 / iOS 16 era) running on bare metal on the Xiaomi Pad 6 (Tianma `m82_36` panel), booting an **unmodified iPadOS 16.7.16 (`iPad6,7` / `J98aAP`, arm64)** userland (`launchd`, `backboardd`, `SpringBoard`) with Adreno 650 Metal-over-Turnip GPU acceleration, tear-free dual-pipe hardware page flips, Novatek NT36532 touch, PM8150B battery telemetry, Wi-Fi (`ath11k`), and Bluetooth (`QCA6390` + A2DP stereo).

> [!WARNING]
> This is an active community porting and research project, not a daily-driver OS. Apple security enforcement (AMFI, code signing, sandbox policies) is relaxed for bring-up. Always back up partitions before modifying UFS; dual-booting via a dedicated `iosroot` partition (e.g. alongside Linux/Nura) is supported without touching Android's `boot` partition.

---

## Hardware Profile & Active Drivers (`pipa-air-11`)

| Component | Hardware on Xiaomi Pad 6 (`pipa`) | Actual Driver & Implementation |
| --- | --- | --- |
| **SoC** | Qualcomm Snapdragon 870 (`SM8250-AC` "kona", 7 nm) | SM8250 platform layer, ARMv8.2-A, XNU `13.5` (`DEVELOPMENT_ARM64_SWEET`) |
| **CPU** | Kryo 585 (1× A77 3.19 GHz Prime, 3× A77 2.42 GHz Gold, 4× A55 1.80 GHz Silver) | PSCI SMP (`cpumask=0xf1`: 1 Silver + 3 Gold + 1 Prime active), scheduler Prime/Gold big-core preference (`0186`), EPSS cpufreq governor + 75 °C cap, GICv3 (PPI 27 timer) |
| **GPU** | Qualcomm Adreno 650 (`670 MHz` SM8250-AC level 7 kept) | `SweetGPU` + `SweetAccelerator` (`IOAcceleratorES`, `sweetmtl=2`) → `SweetMetal2.bundle` (`metal2vulkan` + Mesa Turnip Vulkan: seed-cached surface flush, 512/320 MiB `backboardd` texture pool, 40 MiB Vulkan memory blocks, `TU_FETCH_GMEM_MIN_DRAWS=8`) + in-kernel Adreno 650 2D hardware bilinear blitter (`CP_BLIT` / `RM6_BLIT2DSCALE`) |
| **Display** | 11.0" Tianma IPS LCD, `1800×2880` portrait scanout, 120 Hz dual-DSI (`VIG0`+`VIG1` on `CTL0`, `INTF1`+`INTF2`) | `AppleCLCD` / `IOMobileFramebuffer`: `1540×2464 @2x` Air canvas scaled 90/77 directly by the Adreno 650 2D blitter (`1.39–1.41 ms` median, `0%` CPU, automatic CPU fallback) into 64-byte-aligned `7232`-stride triple-buffered dual-pipe `VIG0`+`VIG1` hardware page flips (`0x9c000000`, `0xd0000000`, `0xd1500000`) with full-Air buffer-exhaustion guard & arrival/request pacing telemetry (`0187`) |
| **Touchscreen** | Novatek NT36532 (Tianma cascade dual-chip) on `qupv3_se4_spi`, TLMM South (`0x0f500000`), RST GPIO 33, IRQ GPIO 39 | Kernel `bsd/dev/sweet_touch.c` cascade FW loader (`novatek_nt36532_m82_fw_tm.bin`), event buffer `0x125800`, 16-bit super-res → `SweetHID` (`air_edge=30` panel px) |
| **Wi-Fi** | Qualcomm QCA6390 over PCIe (`1c00000.qcom,pcie`) | FreeBSD 15.1 LinuxKPI + unmodified Linux 7.0.14 `ath11k` (`en0`, `sweetwifi=12`) |
| **Bluetooth** | Qualcomm QCA6390 over GENI UART (`qupv3_se6_4uart`, 115200 baud) | Kernel `bsd/dev/sweet_bt.c` H4 control socket (`com.sweet.bluetooth`, `sweetbt=6`) + `libsweet-bt.dylib` injected into `bluetoothd`/`BlueTool` |
| **Audio** | 4× Awinic AW88261 Smart PAs (I2C `1-0036/37`, `3-0034/35`, Tertiary TDM DAI 56) + ADSP | **Built-in speakers not yet ported** (upstream Apollo driver is CS35L41 and incompatible). **Bluetooth A2DP stereo** verified in offline playback test |
| **Battery / Power** | PM8150B Gen4 fuel gauge (SPMI SID 2) + KTZ8866 backlight | Kernel `SweetBattery` (`sweetbattery=2`): real SOC %, voltage (mV), signed net current (mA), and Gen4 temperature (°C) |
| **Storage** | UFS 3.1 (`ufshc@1d84000`) | Native UFS driver mounting journaled HFS+ root (`ufsroot=iosroot`) + persistent ring log (`SWEETLOG`) at end of partition |
| **Memory** | 8 GB LPDDR5 (`0x80000000..0xbbb00000`, `0xc0000000..0x280000000`) | `--highmem` maps 4 GiB XNU DRAM at `0x100000000`; unreserved 32-bit RAM (`0xd0000000`/`0xd1500000`) holds extra scanout buffers |
| **Boot Chain** | Unlocked Xiaomi ABL | Zero-flash `fastboot boot` of Android header-v1 boot image (`shim/` + XNU Mach-O + ADT + boot-args) |

---

## Verified Hardware Status

Measured on `pipa-air-11` builds (latest device-tested: patches `0184`–`0187`, XNU CI `52281126555`, `SweetMetal2` CI `52249381982` from `e176e3c`, profile `air-flip` — iPadOS 16.7.16 `20H392`).

| Subsystem | Status | Verified Details & Known Limits |
| --- | --- | --- |
| **Boot Chain** | ✅ Working | Zero-flash `fastboot boot` via `shim/` (header v1); boots straight to iPadOS without modifying Android `boot` |
| **iPadOS SpringBoard** | ✅ Working | `iPad6,7` (`J98aAP`) tablet UI, Dock, multitasking, sharp `1540×2464 @2x` Air canvas, zero `backboardd`/`SpringBoard` crashes |
| **GPU (`SweetMetal2` + 2D Blit)** | ✅ Working | Adreno 650 at **670 MHz** (SM8250-AC OPP level 7, `vlvl 320`) + Turnip Vulkan via `SweetAccelerator` (`sweetmtl=2`, O(1) FIFO BO handle quarantine + stall recovery, seed-cached IOSurface flush skipping `99.1–99.7%` of flushes, 512/320 MiB `backboardd` texture pool, 40 MiB Vulkan memory blocks, default `TU_FETCH_GMEM_MIN_DRAWS=8`); in-kernel 2D hardware bilinear blitter (`CP_BLIT`) passes boot-time self-test with **`0` `DeviceLost`**, **`0` failed commits** (verified up to `7,980/7,980` commits), **`0` SMMU faults**, **`0` recoveries**, **`0` CPU fallbacks** |
| **Display Pipeline** | ✅ Working (Tear-Free, GPU-Scaled) | Triple-buffered dual-pipe `VIG0`+`VIG1` hardware page flips on `CTL0` (`7232`-byte 64-byte-aligned stride), immediate `swap()` wakeup, smart animation-only CPU boost (`>= 22 FPS` -> Gold `2.41 GHz`/Prime `3.19 GHz`), Prime/Gold big-core preference (`0186`, dropping Silver median load from ~45% to `1–17%`), and full-Air buffer-exhaustion guard + interval telemetry (`0187`). Verified **`46–52 FPS` sustained motion** (**`58.8 FPS` peak** 10 s window), **`99.3–99.9%` panel acceptance**, **`1.39–1.41 ms` median 2D blit** (`sweet fb` CPU `< 1%`), **`0` tearing**, **`0` races**, **`0` Air retries**. Remaining gap to locked `60.0 FPS` is userland `backboardd` multi-pass GPU latency (`18–19.5 ms` p95 combined), 320 MiB FIFO `texpool` miss churn under varying-size animations, and 75 °C thermal caps |
| **Touchscreen** | ✅ Working | Novatek NT36532 Tianma cascade FW boots on attempt 1 (`reset state 0xa0`); multi-touch, Home/Dock swipes (`air_edge=30`), flick-down numbers work. Dedicated `123` key switch inconsistent; **stylus/pen not implemented** |
| **Wi-Fi (`ath11k`)** | ✅ Working | Dual-band scan, WPA2 association, IPv4/default route, DNS, and HTTPS verified (Google loaded in Safari on WPA2 hotspot; `0` link drops across 16 min); YouTube page load failed in Air Phase; WPA3 untested |
| **Bluetooth** | ✅ Working (A2DP offline) | QCA6390 HCI/LMP `0xb`, H4 connected to `bluetoothd`, Classic + LE pairing, **A2DP stereo audio confirmed audible** in offline WAV test (`btp`); longer app playback & `mediaserverd` aborts still open |
| **Battery / Gauge** | ✅ Working (Read-only) | Real PM8150B Gen4 readings (`sweetbattery=2`): SOC %, mV, signed net mA, and **247/247 valid temperature samples (`26–31 °C`)**. USB SDP often shows net discharge (~`-404 mA` median) while active; charger control/fast-charge tuning not implemented |
| **Hardware Buttons** | ✅ Working | Power key and volume rockers work; screen off blanks all flip frames and slows vsync timer (`x4`) |
| **Storage & Logging** | ✅ Working | Read/write HFS+ on dedicated `iosroot` UFS partition (`ufsroot=iosroot`) + persistent `SWEETLOG` ring capture |
| **Internal Speakers** | ❌ Not Yet Working | Hardware is 4× AW88261 (`awinic/aw88230_2113_pipa.bin`, 57 regs/profile verified on Linux), not Apollo's CS35L41. Needs ADSP + Tertiary TDM + AW88261 kernel driver |
| **Backlight / Sleep / Misc** | 🚧 Partial / Untested | Panel blank/wake works; deep SoC sleep (RPMh) unverified; KTZ8866 brightness slider / haptics / microphones / cameras not yet brought up on iPadOS |

---

## Building & Booting (`pipa-dev.sh` & `./pipa-build`)

Build, boot, and log capture workflows use `pipa-dev.sh` for manual packaging/booting and `./pipa-build` for unattended GitHub Actions runner retries, Metal-only kernel reuse, and verified local image packaging (set `PIPA_SERIAL`, `PIPA_TABLET`, and `PIPA_WIFI_MAC` in your environment; private firmware blobs, IPSWs, and raw logs stay local and out of git).

### 1. Prerequisites
- Unlocked Xiaomi Pad 6 (`pipa`) with `fastboot`, `mkbootimg`, and `python3` on the host.
- Apple IPSW for **iPadOS 16.7.16 (`20H392`, `iPad6,7` / iPad Pro 12.9" 1st gen)** — arm64 without PAC, matching the XNU 13.5 userland base.
- Vendor firmware blobs extracted from the tablet (never committed to git):
  - Touch: `research/pipa-fw/novatek_nt36532_m82_fw_tm.bin`
  - GPU: `research/pipa-gpu/{a650_gmu.bin,a650_sqe.fw,a650_zap.mdt,a650_zap.b02}`
  - Wi-Fi: `research/pipa-wifi/{amss.bin,m3.bin,bdwlan.elf}`
  - Bluetooth: `research/pipa-bt/{htbtfw20.tlv,htnv20.bin}`
  - Extracted iPad6,7 DeviceTree: `research/ipsw-x/j98aap.adt`

### 2. Create the iPadOS Root Image
```bash
# Assemble 24 GiB HFS+ root from extracted IPSW DMGs (OS, SystemOS, AppOS)
sudo bash tools/mkiosroot.sh OS.dmg SystemOS.dmg AppOS.dmg work-ipsw/ipad67-root.img 24G

# Repair and apply Pad 6 / iPadOS tweaks
sudo fsck.hfsplus -fy work-ipsw/ipad67-root.img
sudo mkdir -p /mnt/ipadroot
sudo mount -t hfsplus -o loop,force work-ipsw/ipad67-root.img /mnt/ipadroot
sudo python3 tools/pipa-root-tweaks.py /mnt/ipadroot
sudo umount /mnt/ipadroot
```
Write `work-ipsw/ipad67-root.img` to a dedicated ≥25 GiB GPT partition named `iosroot` (so Linux/Android partitions remain intact).

### 3. Build & Temporary-Boot the Recommended `air-flip` Image
Download the `xnu-kernel` artifact from GitHub Actions (`xnu.yml`) into `xnu/out-flip/xnu-kernel/` and verify `SHA256SUMS`, then:

```bash
export PIPA_SERIAL="<fastboot-serial>"
export PIPA_TABLET="<user>@<tablet-ip>"
export PIPA_WIFI_MAC="<aa:bb:cc:dd:ee:ff>"

# Build ADT + payload + Android header-v1 boot image (shim/out/pipa-ipad67-air-flip.img)
bash pipa-dev.sh build-air-flip

# Temporary boot (does NOT flash the boot partition)
bash pipa-dev.sh boot air-flip

# After rebooting back to Linux/Nura, pull and summarize the kernel ring log
bash pipa-dev.sh log
```

Other profiles in `pipa-dev.sh`: `air-quiet` (no persistent log writes), `air-phase` (single-buffer paced copy fallback), `air-audio` (offline Bluetooth A2DP stereo probe), and `air-native` (`1800×2880 @2x`).

---

## Key Boot Arguments (`air-flip`, 605 / 607-byte shim limit)

| Argument | Purpose |
| --- | --- |
| `rd=ufsroot0 ufsroot=iosroot ufsrw=1 rootrw=1` | Mounts the dedicated `iosroot` UFS partition read/write |
| `cpumask=0xf1` | Brings up CPU 0 (Silver) + CPUs 4, 5, 6 (Gold) + CPU 7 (Prime) |
| `sweetfb_hz=60 sweetfb_air=1 sweetfb_native=1 sweetfb_smooth=4` | `1540×2464 @2x` Air canvas with immediate `swap()` wakeup and GPU 2D bilinear scaling (`pipa_gpu_blit=1` default, 4-core CPU fallback) |
| `pipa_flip=1` | Enables dual-pipe `VIG0`+`VIG1` hardware page flips on `CTL0` (`7232`-byte 64-byte-aligned stride) using `0xd0000000`/`0xd1500000` (with 1-frame self-test & automatic fallback) |
| `sweetgpu=21 sweetgpukeep=1 sweetgpulevel=7 sweetgpudelay=1 sweetmtl=2` | Brings up Adreno 650 at SM8250-AC **670 MHz** (level 7, clamped safely if unavailable) early and publishes `SweetAccelerator` (`SweetMetal2` Turnip) |
| `sweettouch=1 sweettouchtlmm=0x0f500000 sweettouchrst=33 sweettouchdelay=0 air_edge=30` | Novatek NT36532 Tianma SPI touch + 30 px edge hint threshold |
| `sweetwifi=12 sweetbt=6` | QCA6390 `ath11k` Wi-Fi (`en0`) and Bluetooth H4 (`com.sweet.bluetooth`) |
| `sweetbattery=2` | PM8150B Gen4 fuel gauge (SOC, voltage, signed current, temperature) |
| `sweetinject=/usr/local/lib/libsweet-bt.dylib:bluetoothd,BlueTool;/usr/local/lib/pca.dylib:backboardd` | Bluetooth daemon bridge + Metal2 diagnostic observer |

---

## Repository Structure

```text
├── .github/workflows/       # GitHub Actions CI (xnu.yml / metal2.yml with macos-15 / macos-15-intel / macos-26, bt, audio)
├── NOTES.md                 # Detailed chronological engineering & test logs
├── pipa-build               # Unattended CI runner-retry watcher, Metal-only kernel reuse & verified local packager
├── pipa-dev.sh              # Build, temporary boot, and log-capture script (Air profiles)
├── shim/                    # Bare-metal fastboot boot shim (header v1, C + ARM64 asm)
├── loader/                  # UEFI loader experiments
├── tools/                   # ADT/payload/rootfs builders, log decoder, and verification harnesses
│   ├── mkadt.py             # Apple Device Tree builder (--product-adt, --highmem, firmware blobs)
│   ├── mkpayload.py         # Packs XNU Mach-O + ADT + boot-args
│   ├── mkiosroot.sh         # Builds HFS+ root image from IPSW DMGs
│   ├── pipa-root-tweaks.py  # iPadOS rootfs tweaks for Pad 6
│   ├── pipa-report.py       # Summarizes SWEETLOG captures (--display, --timing, flips, GPU, battery, Wi-Fi, BT)
│   ├── pipa-audio-check.sh  # Read-only Linux check of Pad 6 ADSP/TDM/AW88261 wiring
│   ├── pipa-amp-profiles.py # Read-only parser/validator for Pad 6 AW88261 ACF firmware
│   ├── pipa-power-check.sh  # Read-only Linux PM8150B / qcom-battery sampler
│   ├── validate-repo.py     # Verifies all 187 XNU patches, Python tools, and shell scripts
│   └── root-files/          # Rootfs overlay manifests (mgcache-reset, aegir-off, probes)
├── userland/                # iOS arm64 userland components & probes
│   ├── metal2/              # SweetMetal2 (metal2vulkan + Turnip Vulkan) + CA/Metal timing probes
│   ├── bt-inject/           # libsweet-bt.dylib for bluetoothd / BlueTool
│   ├── audio/               # CoreAudio HAL plugin + btp A2DP stereo probe
│   ├── ca-bridge/           # Legacy OpenGL ES CoreAnimation bridge
│   └── fix/                 # Runtime overrides (libsweet-fix.dylib)
├── wifi/                    # FreeBSD LinuxKPI compatibility layer for ath11k
└── xnu/patches/             # Contiguous 0001–0187 patch series on Apple open-source XNU
```

---

## Credits & Upstream Projects

- **Apple Inc.:** Open-source XNU kernel, IOHIDFamily, and Darwin subsystems.
- **[ios-apollo](https://github.com/aTechGeekDev/ios-apollo):** SM8250 Adreno 650, QCA6390 `ath11k`/BT, display flip, and boot shim foundation.
- **[IOS-26-Hot](https://github.com/nithinyadavamaraboina-online/IOS-26-Hot) & [UniXNU](https://github.com/UniXNU/UniXNU):** `SweetAccelerator` / `NativeAdreno` ABI and `metal2vulkan` Metal-over-Turnip stack.
- **[Hakios](https://github.com/enesuzun2002/hakios-apollo):** SM8250 DPU page-flip, PMIC, and ADSP/audio architecture references.
- **[iPadOS-nabu](https://github.com/mytiantian001/iPadOS-nabu):** Xiaomi tablet bring-up and Novatek touch research.
- **Mainline Linux `pipa` community:** Device tree, Tianma panel, PM8150B Gen4 gauge, and AW88261 hardware documentation.
- **Mesa 3D:** Turnip Adreno Vulkan driver.

## License

- Kernel patches and XNU-derived code follow the Apple Public Source License (APSL 2.0) / upstream component licenses noted in each file.
- Repository tooling and shims are covered by [LICENSE](LICENSE).
- Apple IPSW binaries, iPadOS userland, and Qualcomm/Novatek/Awinic vendor firmware blobs are **not** distributed in this repository.
