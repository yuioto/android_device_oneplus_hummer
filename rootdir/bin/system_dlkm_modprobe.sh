#!/vendor/bin/sh
# SPDX-License-Identifier: Apache-2.0

# Only the ordered, signed GKI boot set is needed, including zsmalloc and zram.
list=/system_dlkm/lib/modules/modules.load
if [ -s "$list" ] && /vendor/bin/modprobe -b --all="$list"; then
    exec /vendor/bin/setprop vendor.hummer.modules.gki 1
fi

echo "hummer: system_dlkm module loading failed" >&2
/vendor/bin/setprop vendor.hummer.modules.gki 0
exit 1
