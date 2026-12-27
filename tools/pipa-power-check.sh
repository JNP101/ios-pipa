#!/bin/sh
# Run on Nura. Read-only sampler, current_now is signed microamps.
set -eu
base=/sys/class/power_supply
b=$base/qcom-battery
u=$base/pm8150b-charger
[ -d "$b" ] && [ -d "$u" ] || exit 1
count=${1:-1}
case $count in ''|*[!0-9]*) exit 2;; esac
[ "$count" -le 360 ] || exit 2
printf 'utc,usb_online,usb_type,usb_limit_ua,usb_ua,usb_uv,battery_ua,battery_uv,soc,temp_deci_c,status\n'
read_field() { cat "$1" 2>/dev/null || printf NA; }
while [ "$count" -gt 0 ]; do
    usb_type=$(read_field "$u/usb_type" | sed -n 's/.*\[\([^]]*\)\].*/\1/p')
    printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
        "$(date -u +%FT%TZ)" "$(read_field "$u/online")" "${usb_type:-unknown}" \
        "$(read_field "$u/current_max")" "$(read_field "$u/current_now")" \
        "$(read_field "$u/voltage_now")" "$(read_field "$b/current_now")" \
        "$(read_field "$b/voltage_now")" "$(read_field "$b/capacity")" \
        "$(read_field "$b/temp")" "$(read_field "$b/status")"
    count=$((count - 1))
    if [ "$count" -gt 0 ]; then sleep 5; fi
done
