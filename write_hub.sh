#!/bin/bash
# Write or check the firmware of the CM418 hub:
#   sudo bash write_hub.sh patch    install the Switch 2 patch (only if the hub holds the stock firmware)
#   sudo bash write_hub.sh stock    restore the stock firmware (also after an incomplete write)
#   sudo bash write_hub.sh check    read only: tell which firmware is in the hub
set -u
cd "$(dirname "$(readlink -f "$0")")" || exit 1
STOCK=cm418-stock-1.bin
PATCH=patch/out/cm418-sw2.img
T=$(date +%Y%m%d-%H%M%S)
HELP="open an issue with all this output: https://github.com/pesa1234/usb-hub-as-switch_dock/issues"
stop() { echo; echo "STOPPED: $*"; exit 1; }
present() { [ "$(grep -lx 1d5c /sys/bus/usb/devices/*/idVendor 2>/dev/null | wc -l)" = 1 ]; }
devnum() { for d in /sys/bus/usb/devices/*; do [ "$(cat "$d/idVendor" 2>/dev/null)" = 1d5c ] && cat "$d/devnum"; done; }
dump() { python3 -I dump_fl7102.py "$@"; }

case "${1:-}" in
    patch) WANT=$PATCH ;;
    stock) WANT=$STOCK ;;
    check) WANT= ;;
    *) stop "choose patch, stock or check. Nothing was written." ;;
esac
[ "$(id -u)" = 0 ] || stop "run it with sudo. Nothing was written."
sha256sum --check --quiet <<S || stop "files missing or different from the expected ones. Nothing was written."
3fd9b08497d5517953005aabcb19fd4563384dbd8d99f79b08deaa2179b47802  $STOCK
6e5928e09ce8da95f822cf97be97e8aad4b0b497ed9d85a350b2a2507a25085a  $PATCH
S
present || stop "hub not found (or more than one). Nothing was written."

if [ "$1" = check ]; then
    dump "hub-$T-check" || stop "the read failed or is not stable."
    if cmp -s "hub-$T-check-1.bin" "$STOCK"; then echo; echo "IN THE HUB: stock firmware"
    elif cmp -s "hub-$T-check-1.bin" "$PATCH"; then echo; echo "IN THE HUB: Switch 2 patch"
    else stop "the content is neither the stock firmware nor the patch. Keep the hub connected and $HELP"; fi
    exit 0
fi

echo "== 1/3 Reading before the write"
if [ "$1" = patch ]; then
    dump "hub-$T-before" "$STOCK" || stop "the hub does not hold the expected stock firmware. Nothing was written."
else
    dump "hub-$T-before" "$STOCK" || echo "(the current content is not the stock firmware: expected when restoring)"
fi

echo; echo "== 2/3 Writing: $1. Do NOT unplug the hub or turn off the PC."
BEFORE=$(devnum)
python3 -I write_fl7102.py "$WANT"
case $? in
    0) ;;
    3) stop "write not completed. Do NOT unplug the hub, do not run anything else and $HELP" ;;
    *) stop "the writer did not start. Nothing was written." ;;
esac

echo; echo "== 3/3 Waiting for the hub to restart (60 s at most)"
for _ in $(seq 60); do sleep 1; AFTER=$(devnum); [ -n "$AFTER" ] && [ "$AFTER" != "$BEFORE" ] && break; done
[ -n "$AFTER" ] || stop "the hub did not come back. Do not try again: $HELP"
[ "$AFTER" != "$BEFORE" ] || stop "memory written and verified, but the hub did not restart. Please $HELP"
sleep 3
dump "hub-$T-after" "$WANT" || stop "the content read back differs, or the read failed. Keep the hub connected and $HELP"
echo; echo "SUCCESS ($1): the hub restarted and every byte matches."
