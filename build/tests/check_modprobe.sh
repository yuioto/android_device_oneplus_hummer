#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Usage: build/tests/check_modprobe.sh <kernel dist or extracted image root>
set -euo pipefail
umask 022
dist=$(realpath "${1:?Specify the kernel dist directory}")
testdir=$(dirname "$(realpath "$0")")
cd "${ANDROID_BUILD_TOP:-$testdir/../../../../..}"
src=system/core/libmodprobe
version=$(sed -n 's/^[[:space:]]*ClangDefaultVersion = "\([^"]*\)".*/\1/p' build/soong/cc/config/global.go)
clang="${LLVM_PREBUILTS_BASE:-prebuilts/clang/host}/linux-x86/${LLVM_PREBUILTS_VERSION:-${version:?missing Soong Clang version}}/bin"
lib=$(realpath "${ANDROID_HOST_OUT:-out/host/linux-x86}/lib64")
tmp=$(mktemp -d)
trap 'rm -f "$tmp/check_modprobe"; rmdir "$tmp"' EXIT
"$clang/clang++" -std=c++20 -stdlib=libc++ -nostdlib++ -pthread -O1 -fuse-ld=lld \
    -ffunction-sections -fdata-sections -Wl,--gc-sections \
    -I"$src/include" -Isystem/libbase/include -Isystem/logging/liblog/include \
    "$testdir/check_modprobe.cpp" "$src"/{utils,libmodprobe,module_config,module_dependency_graph}.cpp \
    -L"$lib" -Wl,-rpath,"$lib" -lbase -llog -lc++ -o "$tmp/check_modprobe"
symbols=$("$clang/llvm-nm" -C "$tmp/check_modprobe")
if grep -q 'android::modprobe::InitModule(' <<<"$symbols"; then
    echo 'unexpected real module insertion helper linked' >&2
    exit 1
fi
check() {
    timeout 30s "$tmp/check_modprobe" "$dist/$1/lib/modules" "$2/lib/modules" "$3" "${4:-modules.load}"
}
boot=vendor_boot
if [[ -d "$dist/vendor_ramdisk/lib/modules" ]]; then boot=vendor_ramdisk; fi
for mode in sequential parallel; do
    check "$boot" "" "$mode"
    if [[ -f "$dist/$boot/lib/modules/modules.load.recovery" ]]; then
        check "$boot" "" "$mode" modules.load.recovery
    fi
done
check system_dlkm /system sequential
check vendor_dlkm /vendor sequential
