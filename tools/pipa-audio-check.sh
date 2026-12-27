#!/bin/sh
# Run on Nura via ssh ... 'sh -s' < tools/pipa-audio-check.sh.
# Only inspect the bound Linux drivers, live DT, firmware metadata and mixer.
set -eu
prop() { tr -d '\000' < "$1"; }
cells() { od -An -tx1 -v "$1" | tr -d ' \n'; }
fail() { echo "Unexpected Pad 6 audio configuration ($*)" >&2; exit 1; }
link=/proc/device-tree/sound/speaker-dai-link
[ "$(prop "$link/link-name")" = 'Tertiary TDM Playback' ] || fail route
[ "$(cells "$link/cpu/sound-dai" | cut -c9-)" = 00000038 ] || fail dai
order=$(cells "$link/codec/sound-dai")
handles=''
for pair in 1-0036:PR:0:144 1-0037:SL:1:62 3-0034:PL:2:6 3-0035:SR:3:78; do
    saved=$IFS
    IFS=:
    set -- $pair
    IFS=$saved
    dev=/sys/bus/i2c/devices/$1
    node=$dev/of_node
    [ "$(prop "$node/compatible")" = awinic,aw88261 ] || fail "$1 chip"
    [ -L "$dev/driver" ] || fail "$1 unbound"
    [ "$(prop "$node/sound-name-prefix")" = "Amplifier $2" ] || fail "$1 label"
    [ "$(cells "$node/awinic,audio-channel")" = "$(printf '%08x' "$3")" ] || fail "$1 channel"
    [ "$(cells "$node/reset-gpios" | cut -c9-)" = "$(printf '%08x00000000' "$4")" ] || fail "$1 reset"
    fw=$(prop "$node/firmware-name")
    [ "$fw" = awinic/aw88230_2113_pipa.bin ] && [ "$(wc -c < /lib/firmware/"$fw")" -eq 5232 ] || fail firmware
    ph=$(cells "$node/phandle")
    case $2 in PL) handles=$ph$handles ;; *) handles=$handles$ph ;; esac
    printf '%s AW88261 %s channel=%s reset=%s ' "$1" "$2" "$3" "$4"
    amixer -c 0 sget "Amplifier $2 Profile Set" | tail -1
done
[ "$handles" = "$order" ] || fail 'codec order'
echo 'Tertiary TDM playback DAI 56, codec order PL PR SL SR'
for dev in /sys/class/remoteproc/*; do
    if [ "$(cat "$dev/name")" = adsp ]; then echo "ADSP $(cat "$dev/state")"; fi
done
amixer -c 0 sget 'TERT_TDM_RX_0 Audio Mixer MultiMedia1'
