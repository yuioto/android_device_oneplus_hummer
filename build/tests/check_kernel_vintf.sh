#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run at the Android root after check-vintf-all. No device is required.
set -euo pipefail
umask 022
out=${OUT_DIR:-out}
product=${ANDROID_PRODUCT_OUT:-$out/target/product/hummer}
host=${ANDROID_HOST_OUT:-$out/host/linux-x86}/bin
kernel=${1:-$product/kernel}
system=${2:-$product/system}
apex="$product/obj/PACKAGING/check_vintf_all_intermediates/apex"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
test -s "$apex/apex-info-list.xml"
"$host/xmllint" --noout --schema system/libvintf/xsd/compatibilityMatrix/compatibility_matrix.xsd \
    "$system/etc/vintf/compatibility_matrix.device.xml"
python3 -B build/make/tools/extract_kernel.py --tools "lz4:$host/lz4" --input "$kernel" \
    --output-configs "$tmp/config" --output-release "$tmp/release"
args=(--check-compat --dirmap /system:"$system" --dirmap /apex:"$apex"
      --property ro.product.first_api_level=35 --property ro.boot.product.hardware.sku=)
for part in vendor odm product system_ext; do
    args+=(--dirmap "/$part:$product/$part")
done
check() {
    "$host/checkvintf" "${args[@]}" --property "ro.boot.product.vendor.sku=$sku" \
        --kernel "$tmp/release:$1" > "$tmp/check.log" 2>&1
}
for sku in sun ''; do
    check "$tmp/config" || { cat "$tmp/check.log" >&2; exit 1; }
    for option in ARM64_4K_PAGES ANDROID_BINDER_IPC_RUST DM_USER ZRAM_BACKEND_LZ4; do
        sed "/^CONFIG_${option}=/d" "$tmp/config" > "$tmp/incomplete"
        if check "$tmp/incomplete" || ! grep -Fq "Missing config CONFIG_$option" "$tmp/check.log"; then
            echo "Expected VINTF to reject missing CONFIG_$option" >&2
            cat "$tmp/check.log" >&2
            exit 1
        fi
    done
    echo "VINTF OK for $(cat "$tmp/release"), sku=${sku:-default}, 4 negative cases"
done
