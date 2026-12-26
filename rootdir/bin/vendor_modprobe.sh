#!/vendor/bin/sh
# SPDX-License-Identifier: Apache-2.0

# Load every vendor entry, even if one of the earlier GKI drivers failed.
list=/vendor_dlkm/lib/modules/modules.load
if [ -s "$list" ] && /vendor/bin/modprobe -b --all="$list" &&
        [ "$(/vendor/bin/getprop vendor.hummer.modules.gki)" = 1 ]; then
    exec /vendor/bin/setprop vendor.all.modules.ready 1
fi

echo "hummer: incomplete system_dlkm or vendor_dlkm module load" >&2
/vendor/bin/setprop vendor.all.modules.ready 0
exit 1
