#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from the Android root with the installed partition trees.
set -euo pipefail
umask 022
out=${OUT_DIR:-out}
product=${ANDROID_PRODUCT_OUT:-$out/target/product/hummer}
host=${ANDROID_HOST_OUT:-$out/host/linux-x86}/bin
vendor=${1:-$product/vendor}
args=()
for part in system system_ext product vendor odm; do
    root="$product/$part"
    if [[ $part == vendor ]]; then root="$vendor"; fi
    context=$part
    if [[ $part == system ]]; then context=plat; fi
    args+=("--out_$part=$root" -p "$root/etc/passwd"
           "--property-contexts=$root/etc/selinux/${context}_property_contexts")
done
"$host/host_init_verifier" "${args[@]}"
for script in init.qcom.rc init.qti.kernel.rc init.qti.kernel.target.rc init.target.rc; do
    "$host/host_init_verifier" -p "$vendor/etc/passwd" \
        --property-contexts="$vendor/etc/selinux/vendor_property_contexts" \
        "$vendor/etc/init/hw/$script"
done
echo "Parsed init scripts and property contexts for all five partitions"
