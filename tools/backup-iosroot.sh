#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
tablet=${PIPA_TABLET:?Set PIPA_TABLET}
remote() {
    ssh -T -o ConnectTimeout=10 -o ServerAliveInterval=15 "$tablet" "$@"
}

remote 'lsblk -b -o NAME,SIZE,PARTLABEL,FSTYPE,MOUNTPOINT /dev/sda34 /dev/sda35 >&2'
check='set -eu
test "$(lsblk -dnro PARTLABEL /dev/sda35)" = iosroot
test "$(lsblk -dnro FSTYPE /dev/sda35)" = hfsplus
test -z "$(lsblk -dnro MOUNTPOINTS /dev/sda35)"
lsblk -bnro SIZE -d /dev/sda35'
size=$(remote "$check") || {
    echo "Cannot verify an unmounted HFS+ iosroot on /dev/sda35." >&2
    exit 1
}
[[ $size =~ ^[0-9]+$ && $size -ge 25769803776 ]]
mkdir -p backups
available=$(df -B1 --output=avail backups | tail -1)
if (( available < size + 1073741824 )); then
    echo "Insufficient free space for backup." >&2
    exit 1
fi
partial=$(mktemp backups/iosroot-XXXXXXXX.partial)
trap 'rm -f -- "$partial"' EXIT
image=${partial%.partial}.img
echo "Reading $size bytes from Nura..."
remote 'sudo -n dd if=/dev/sda35 bs=4M' | dd of="$partial" bs=4M conv=fsync status=progress
[[ $(stat -c %s "$partial") == "$size" ]]
echo "Checking SHA-256 against the tablet..."
local_hash=$(sha256sum "$partial")
source_hash=$(remote 'sudo -n sha256sum /dev/sda35')
[[ ${local_hash%% *} == "${source_hash%% *}" && $(remote "$check") == "$size" ]] || {
    echo "Backup verification failed." >&2
    exit 1
}
mv -n "$partial" "$image"
[[ ! -e $partial ]]
printf '%s  %s\n' "${local_hash%% *}" "$image" > "$image.sha256"
echo "Verified backup: $image"
