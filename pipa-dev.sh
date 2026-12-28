#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

SERIAL="${PIPA_SERIAL:-}"
TABLET="${PIPA_TABLET:-}"
KERNEL="xnu/out-patched/xnu-kernel/kernel.development.sweet.cascade"
ADT="shim/out/pipa-tm-gpu.adt"
PAYLOAD="shim/out/payload-tm-south.bin"
IMG="shim/out/pipa-tm-south.img"
CMDLINE="debug=0xc serial=3 cpumask=0xf1 keepsyms=1 -noprogress rd=ufsroot0 ufsroot=iosroot unentitled_ios_sim_launch=1 wdt=-1 ufsrw=1 rootrw=1 launchd_unsecure_cache=1 ufslogsecs=1 sweetfb_hz=60 sweetfb_fit=0 sweetfb_noconsole=1 sweetfb_stats=0 sweetwifi=12 sweetbt=6 sweetgpu=21 sweetgpukeep=1 sweetgpulevel=6 sweetmtl=2 sweetsample=- sweetnull=backboardd,SpringBoard,bluetoothd,BlueTool,mediaserverd sweethidtest=1 sweettouch=1 sweettouchstage=4 sweettouchfw=1 sweettouchtlmm=0x0f500000 sweettouchrst=33 sweettouchirq=39 sweettouchbuf=0x125800 sweettouchdelay=0 sweettouchpoll=4 sweettouch_debug=0"

cmd_build() {
  local display=(--width 1800 --height 2880 --scale 3)
  local profile="${1:-}"
  if [[ -n "$profile" ]]; then
    local width=1800 height=2880
    if [[ "$profile" == air* ]]; then
      if [[ "$profile" != air-native ]]; then
        width=1540
        height=2464
      fi
      KERNEL="xnu/out-air/xnu-kernel/kernel.development.sweet"
      CMDLINE="${CMDLINE/sweetfb_fit=0/sweetfb_air=1 sweetfb_native=1}"
    fi
    display=(--width "$width" --height "$height" --scale 2
             --product-adt research/ipsw-x/j98aap.adt
             --files-from tools/root-files/mgcache-reset.txt)
    ADT="shim/out/pipa-ipad67-$profile.adt"
    PAYLOAD="shim/out/payload-ipad67-$profile.bin"
    IMG="shim/out/pipa-ipad67-$profile.img"
    # XNU defaults to 10-second frame statistics and touch stage 4,
    # firmware enabled, 4 ms polling. Keep the 607-byte boot line intact.
    CMDLINE="${CMDLINE/ sweetfb_stats=0/}"
    CMDLINE="${CMDLINE/ sweettouchstage=4 sweettouchfw=1/}"
    CMDLINE="${CMDLINE/ sweettouchpoll=4/}"
    local smooth=0 bridge= probe= kernel_dir= ca_profile=
    case "$profile" in
      air-smooth)    smooth=1 ;;
      air-adaptive)  smooth=2; kernel_dir=adaptive ;;
      air-gpu)       smooth=2; kernel_dir=adaptive; probe=vktest ;;
      air-metal)     smooth=2; kernel_dir=adaptive; probe=mtlprobe ;;
      air-ca)        smooth=2; kernel_dir=adaptive; ca_profile=ca ;;
      air-ca-smooth) smooth=1; kernel_dir=adaptive; ca_profile=ca ;;
      air-stage)     smooth=3; kernel_dir=stage; ca_profile=ca ;;
      air-phase|air-audio) smooth=4; kernel_dir=phase; ca_profile=ca ;;
      air-flip)            smooth=4; kernel_dir=flip; ca_profile=ca ;;
      air-touch|air-quiet|air-native) smooth=4; kernel_dir=touch; ca_profile=ca ;;
      air-batch|air-net) smooth=4; kernel_dir=batch; ca_profile=ca ;;
      air-sync)      smooth=4; kernel_dir=scale; ca_profile=ca ;;
      air-scale)     smooth=4; kernel_dir=scale; ca_profile=scale ;;
    esac
    if (( smooth )); then
      CMDLINE="${CMDLINE/ sweettouch_debug=0/ sweetfb_smooth=$smooth}"
    fi
    if [[ -n "$kernel_dir" ]]; then
      KERNEL="xnu/out-$kernel_dir/xnu-kernel/kernel.development.sweet"
      # Patch 0171 sets the event buffer to 0x125800 by default.
      CMDLINE="${CMDLINE/sweettouchbuf=0x125800/sweetbattery=2}"
      local marker='adaptive smoothing'
      case "$kernel_dir" in
        stage) marker='Air staged' ;;
        phase) marker='Air phase hits' ;;
        flip)  marker='work-steal threads' ;;
        touch) marker='SWEET HID: Air edge' ;;
        batch) marker='Air crossed' ;;
        scale) marker='Air GPU handoff' ;;
      esac
      if ! grep -aq "$marker" "$KERNEL" || ! grep -aq 'PM8150B gauge' "$KERNEL"; then
        echo "Missing $kernel_dir kernel features in $KERNEL" >&2
        return 1
      fi
    fi
    if [[ -n "$ca_profile" || -n "$probe" ]]; then
      # IRQ 39 is the default. Start Adreno before backboardd looks for Metal.
      CMDLINE="${CMDLINE/sweettouchirq=39/sweetgpudelay=1}"
    fi
    if [[ -n "$ca_profile" ]]; then
      if [[ "$ca_profile" == scale ]]; then
        bash userland/metal2/probe/build-scale.sh
      else
        bash userland/metal2/probe/build.sh ca
      fi
      display+=(--files-from "tools/root-files/pipa-$ca_profile.txt")
      # Keep Bluetooth enabled. Limit console mirroring for this capture.
      CMDLINE="${CMDLINE/,bluetoothd,BlueTool,mediaserverd/}"
      bridge=";/usr/local/lib/p$ca_profile.dylib:backboardd"
    elif [[ -n "$probe" ]]; then
      if [[ "$probe" == mtlprobe ]]; then
        bash userland/metal2/probe/build.sh
      fi
      CMDLINE="${CMDLINE/BlueTool,mediaserverd/BlueTool,mediaserverd,$probe}"
      display+=(--files-from "tools/root-files/pipa-$probe.txt")
    fi
    CMDLINE+=" sweetinject=/usr/local/lib/libsweet-bt.dylib:bluetoothd,BlueTool$bridge"
    if [[ "$profile" == air-net || "$profile" == air-touch ]]; then
      # sweetnull defaults to this same process list. Keep DNS name logging off.
      CMDLINE="${CMDLINE/sweetnull=backboardd,SpringBoard/net_trace=4096}"
      [[ "$CMDLINE" == *" net_trace=4096 "* ]] || return 1
    fi
    if [[ "$profile" == air-quiet || "$profile" == air-native ]]; then
      # Do not start the persistent console writer. Leave older captures intact.
      CMDLINE="${CMDLINE/ufslogsecs=1/sweetlog=0}"
      CMDLINE="${CMDLINE/ sweetnull=backboardd,SpringBoard/}"
      [[ "$CMDLINE" == *" sweetlog=0 "* && "$CMDLINE" != *"net_trace="* ]] || return 1
    fi
    if [[ "$profile" == air-phase || "$profile" == air-audio || "$profile" == air-flip ]]; then
      # No packet trace or digitizer coordinates. Retain driver counters.
      CMDLINE="${CMDLINE/ sweetnull=backboardd,SpringBoard/}"
      CMDLINE+=" air_edge=30 air_phase=7200"
      if [[ "$profile" == air-flip ]]; then
        CMDLINE="${CMDLINE/sweetgpulevel=6/sweetgpulevel=7}"
        CMDLINE+=" pipa_flip=1"
      fi
      [[ "$CMDLINE" != *"net_trace="* && "$CMDLINE" != *"sweettouch_debug=1"* ]] || return 1
    fi
    if [[ "$profile" == air-audio ]]; then
      bash userland/audio/probe/build.sh
      display+=(--files-from tools/root-files/pipa-btp.txt)
      CMDLINE+=" sweetnull=btp"
    fi
    if [[ "$profile" == air-native ]]; then
      # Use the panel canvas directly. Keep the same HID edge threshold.
      CMDLINE+=" sweetfb_fit=0"
    fi
    if [[ "$profile" == air-touch || "$profile" == air-quiet || "$profile" == air-native ]]; then
      CMDLINE+=" air_edge=30"
    fi
    if [[ ${#CMDLINE} -gt 607 ]]; then
      echo "Boot arguments exceed the shim limit" >&2
      return 1
    fi
  fi
  python3 tools/mkadt.py "$ADT" \
    --highmem "${display[@]}" --gic 0x16a00000 \
    --touch-fw research/pipa-fw/novatek_nt36532_m82_fw_tm.bin \
    --files-from shim/out/pipa-files-local.txt \
    --files-from tools/root-files/aegir-off.txt \
    --wifi-fw research/pipa-wifi \
    --wifi-board research/pipa-wifi/bdwlan.elf \
    --wifi-mac "${PIPA_WIFI_MAC:?Set PIPA_WIFI_MAC}" \
    --bt-fw research/pipa-bt \
    --gmu-fw research/pipa-gpu/a650_gmu.bin \
    --sqe-fw research/pipa-gpu/a650_sqe.fw \
    --zap-mdt research/pipa-gpu/a650_zap.mdt \
    --zap-seg research/pipa-gpu/a650_zap.b02
  if [[ "$profile" == air* ]] && ! grep -aq sweetfb_air "$KERNEL"; then
    echo "Install the XNU artifact built with patch 0172 in xnu/out-air/xnu-kernel first" >&2
    return 1
  fi
  python3 tools/mkpayload.py "$KERNEL" "$ADT" "$PAYLOAD" --cmdline "$CMDLINE"
  mkbootimg --header_version 1 --kernel shim/out/kernel_with_dtb --ramdisk "$PAYLOAD" \
    --base 0x10000000 --kernel_offset 0x0 --ramdisk_offset 0x02000000 \
    --tags_offset 0x00000100 --pagesize 2048 \
    --os_version 17.0.0 --os_patch_level 2035-06 -o "$IMG"
  ls -lh "$IMG"
}

cmd_boot() {
  : "${SERIAL:?Set PIPA_SERIAL}"
  local image="$IMG"
  case "${1:-}" in
    air|air-smooth|air-adaptive|air-gpu|air-metal|air-ca|air-stage|air-ca-smooth|air-scale|air-sync|air-batch|air-net|air-touch|air-quiet|air-native|air-phase|air-audio|air-flip|ipad-test) image="shim/out/pipa-ipad67-$1.img" ;;
    ipad) image=shim/out/pipa-ipad67.img ;;
    "") ;;
    *) echo "Unknown boot profile: $1" >&2; return 1 ;;
  esac
  if [[ ! -s "$image" ]]; then
    echo "Missing boot image: $image" >&2
    return 1
  fi
  fastboot -s "$SERIAL" boot "$image"
}

cmd_log() (
  umask 077
  local capture
  capture=$(mktemp -d work-ipsw/boot-log-XXXXXXXX)
  ssh -T "${TABLET:?Set PIPA_TABLET}" '
    set -e
    grep -qx PARTNAME=iosroot /sys/class/block/sda35/uevent
    bytes=$(sudo -n blockdev --getsize64 /dev/sda35)
    blocks=$((bytes / 4096))
    test "$blocks" -gt 1025
    sudo -n dd if=/dev/sda35 bs=4096 skip=$((blocks - 1025)) count=1025 status=none
  ' > "$capture/sweetlog.bin"
  test "$(wc -c < "$capture/sweetlog.bin")" -eq 4198400
  python3 tools/pipa-log.py "$capture/sweetlog.bin" "$capture/sweetlog.txt"
  echo "Saved $capture/sweetlog.txt"
  cp "$capture/sweetlog.bin" work-ipsw/sweetlog.bin
  cp "$capture/sweetlog.txt" work-ipsw/sweetlog-latest.txt
  local log="$capture/sweetlog.txt"
  python3 tools/pipa-report.py "$log"
  echo "=== DISPLAY ==="
  grep -aE "SWEET FLIP:|SWEET FB: (AppleCLCD|GPU scaling)" "$log" || true
  grep -aF "reached the panel" "$log" | tail -n 6 || true
  grep -aE "PIPA CA: scale|SWEET FB: Air (staging|GPU|staged|flip)" "$log" | tail -n 14 || true
  echo "=== TOUCH ==="; grep -ai "SWEET TOUCH" "$log" | tail -n 12 || true
  echo "=== WIFI ===";  grep -ai "SWEET WIFI"  "$log" | tail -n 12 || true
  echo "=== BT ===";    grep -ai "SWEET BT"    "$log" | tail -n 6  || true
  echo "=== GPU ===";   grep -ai "SWEET GPU"   "$log" | tail -n 6  || true
  grep -aE 'SWEET BT: (H4:|iOS: HCI .*refused by the chip)|Bluetooth error - restarting' "$log" | tail -n 8 || true
  grep -aE 'SWEET BT: iOS: HCI 0x(401|200b|200c|2041|2042) ' "$log" | tail -n 8 || true
  echo "=== NETWORK EVENTS ==="
  grep -aEi '^(apple80211: (the station says: (a join|the link)|join request)|SweetBluetooth:|SWEET BT: H4:|SWEET (WIFI|BT): .*(assoc|joined|disconnect|pairing|timed out|failed))' "$log" | tail -n 12 || true
  echo "=== POWER ==="
  grep -aE '^(SWEET BATTERY:|apollo backlight: .*WLED is)' "$log" | tail -n 4 || true
  grep -aEi '^(SWEET (SLEEP|POWER):|SWEET FB: .*(display off|display on|blank|wake|sleep))' "$log" | tail -n 12 || true
  grep -aF "SWEET CPUFREQ:" "$log" | tail -n 2 || true
)

cmd_cycle() {
  cmd_build
  : "${SERIAL:?Set PIPA_SERIAL}"
  ssh -t "${TABLET:?Set PIPA_TABLET}" 'sudo reboot bootloader' || true
  echo "Waiting for fastboot device $SERIAL ..."
  for _ in $(seq 1 40); do
    if fastboot devices | grep -q "$SERIAL"; then
      cmd_boot
      return 0
    fi
    sleep 1
  done
  echo "Timed out waiting for fastboot device $SERIAL" >&2
  return 1
}

cmd_watch_xnu() {
  local repo="JNP101/ios-pipa"
  echo "Watching & auto-retrying xnu.yml on $repo until success..."
  while true; do
    local line id status conclusion
    line="$(gh run list -R "$repo" -w xnu.yml -L 1 --json databaseId,status,conclusion --jq '.[0] | "\(.databaseId) \(.status) \(.conclusion)"')"
    read -r id status conclusion <<< "$line"
    echo "[$(date +%H:%M:%S)] run=$id status=$status conclusion=${conclusion:-none}"
    if [[ "$status" == "completed" && "$conclusion" == "success" ]]; then
      echo "Build succeeded! Downloading artifact to xnu/out-patched/ ..."
      mkdir -p xnu/out-patched
      gh run download "$id" -R "$repo" -D xnu/out-patched
      echo "Done! Artifact saved in xnu/out-patched/"
      return 0
    elif [[ "$status" == "completed" ]]; then
      echo "Run failed/cancelled ($conclusion). Retrying in 10s..."
      sleep 10
      gh workflow run xnu.yml -R "$repo"
    else
      sleep 120
    fi
  done
}

case "${1:-}" in
  build) cmd_build ;;
  build-air|build-air-smooth|build-air-adaptive|build-air-gpu|build-air-metal|build-air-ca|build-air-stage|build-air-ca-smooth|build-air-scale|build-air-sync|build-air-batch|build-air-net|build-air-touch|build-air-quiet|build-air-native|build-air-phase|build-air-audio|build-air-flip|build-ipad-test) cmd_build "${1#build-}" ;;
  boot)  cmd_boot "${2:-}" ;;
  log)   cmd_log ;;
  all)   cmd_build && cmd_boot ;;
  cycle) cmd_cycle ;;
  watch-xnu) cmd_watch_xnu ;;
  *) echo "Usage: $0 {build|build-air|build-air-smooth|build-air-adaptive|build-air-gpu|build-air-metal|build-air-ca|build-air-stage|build-air-ca-smooth|build-air-scale|build-air-sync|build-air-batch|build-air-net|build-air-touch|build-air-quiet|build-air-native|build-air-phase|build-air-audio|build-air-flip|build-ipad-test|boot [ipad|air|air-smooth|air-adaptive|air-gpu|air-metal|air-ca|air-stage|air-ca-smooth|air-scale|air-sync|air-batch|air-net|air-touch|air-quiet|air-native|air-phase|air-audio|air-flip|ipad-test]|log|all|cycle|watch-xnu}"; exit 1 ;;
esac
