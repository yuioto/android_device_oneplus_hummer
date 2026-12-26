#!/usr/bin/env -S PYTHONPATH=../../../tools/extract-utils python3
#
# SPDX-FileCopyrightText: 2026 The Yukire Project
# SPDX-License-Identifier: Apache-2.0
#
# Proprietary vendor/odm blob extractor for OnePlus Ace 5 Pro (PKR110 / hummer / SM8750)
# Uses LineageOS / AOSP tools/extract-utils Python framework.
# Baseline firmware: ColorOS 17 PKR110_17.0.0.101(CN01)
#

import re
from pathlib import Path

from extract_utils.fixups_blob import (
    blob_fixup,
    blob_fixups_user_type,
)
from extract_utils.fixups_lib import (
    lib_fixup_remove,
    lib_fixups,
    lib_fixups_user_type,
)
from extract_utils.main import (
    ExtractUtils,
    ExtractUtilsModule,
)

namespace_imports = [
    'device/oneplus/hummer',
    'hardware/qcom-caf/bootctrl',
    'hardware/qcom-caf/thermal',
    'hardware/qcom-caf/wlan/qcwcn',
    'hardware/qcom-caf/wlan',
    'vendor/qcom/opensource/dataservices',
    'vendor/qcom/opensource/power',
    'vendor/qcom/opensource/usb',
]


def lib_fixup_vendor_suffix(lib: str, partition: str, *args, **kwargs):
    return f'{lib}_{partition}' if partition == 'vendor' else None


def lib_fixup_keep(lib: str, *args, **kwargs):
    return lib


lib_fixups: lib_fixups_user_type = {
    **lib_fixups,
    (
        'libprotobuf-cpp-lite-21.12',
        'libprotobuf-cpp-full-21.12',
    ): lib_fixup_keep,
}


def use_android_zram(ctx, file, file_path, *args, **kwargs):
    # Keep vendor VM and storage tuning. Only mmd_setup may initialize zram0.
    path = Path(file_path)
    text = path.read_text()
    prefix, marker, body = text.partition('function configure_memory_parameters() {')
    if not marker:
        raise ValueError('missing Qualcomm memory setup')
    replacement = '\t# mmd_setup owns zram0\n\techo 0 > /proc/sys/vm/page-cluster'
    fixed, count = re.subn(
        r'(?ms)^#ifdef OPLUS_FEATURE_ZRAM_OPT\n.*?^#endif /\*OPLUS_FEATURE_ZRAM_OPT\*/$',
        replacement, body,
    )
    if count > 1 or fixed.count(replacement) != 1 or re.search(
        r'(?m)^[ \t]*(?:oplus_)?configure_(?:zram_parameters|hybridswap)\b', fixed
    ):
        raise ValueError('review vendor zram initialization before building')
    if count:
        path.write_text(prefix + marker + fixed)


blob_fixups: blob_fixups_user_type = {
    'vendor/bin/init.kernel.post_boot-memory.sh': blob_fixup().call(use_android_zram),
    # Do not trigger the debug powersave fallback when cpufreq is still probing.
    'vendor/bin/init.kernel.post_boot-sun.sh': blob_fixup()
        .regex_replace(
            r'(?m)^([ \t]+)fallback_setting[ \t]*$',
            r'\1: # Keep the current governor on unknown topologies',
        ),
    'odm/lib64/libsensorbridge.so': blob_fixup()
        .replace_needed(
            'android.hardware.sensors-V2-ndk.so',
            'android.hardware.sensors-V3-ndk.so',
        ),
    (
        'odm/bin/hw/android.hardware.security.keymint-service.strongbox-nxp',
        'odm/lib64/libjc_keymint3.nxp.so',
    ): blob_fixup()
        .replace_needed(
            'android.hardware.security.keymint-V3-ndk.so',
            'android.hardware.security.keymint-V4-ndk.so',
        ),
    (
        'vendor/lib64/camera/components/com.qti.node.dewarp.so',
        'vendor/lib64/hw/com.qti.chi.override.so',
        'vendor/lib64/libcamximageformatutils.so',
        'vendor/lib64/libchifeature2.so',
        'vendor/lib64/vendor.qti.hardware.camera.offlinecamera-service-impl.so',
    ): blob_fixup()
        .remove_needed('android.hardware.graphics.allocator-V1-ndk.so'),
    (
        'vendor/lib64/libpwirishalwrapper.so',
        'vendor/lib64/libsdmclient.so',
    ): blob_fixup()
        .replace_needed(
            'android.hardware.graphics.common-V5-ndk.so',
            'android.hardware.graphics.common-V7-ndk.so',
        ),
    (
        'vendor/lib64/hw/libaudiocorehal.qti.so',
        'odm/lib64/hw/libvirtualaudio.so',
        'odm/lib64/libaudiobinauralrecord.so',
        'odm/lib64/soundfx/liboplusMssEffectsAidl.so',
    ): blob_fixup()
        .replace_needed(
            'android.media.audio.common.types-V4-ndk.so',
            'android.media.audio.common.types-V5-ndk.so',
        )
        .remove_needed('android.media.audio.common.types-V3-ndk.so'),
    'vendor/lib64/libwfdmmsrc_proprietary.so': blob_fixup()
        .replace_needed(
            'android.media.audio.common.types-V2-ndk.so',
            'android.media.audio.common.types-V3-ndk.so',
        ),
    'odm/etc/init/init.camera_process.rc': blob_fixup()
        .regex_replace(r'\non property:sys\.camera\.user\.removed=\*\n\s+delete_recursion.*', ''),
    (
        'vendor/lib64/libloc_api_v02.so',
        'vendor/lib64/libloc_core.so',
    ): blob_fixup()
        .add_needed('libbase.so'),
    'vendor/lib64/libtensorflowlite_c_qti.so': blob_fixup()
        .fix_soname(),
    'vendor/lib64/libVoiceSdk.so': blob_fixup()
        .replace_needed(
            'libtensorflowlite_c.so',
            'libtensorflowlite_c_qti.so',
        ),
    'odm/lib64/soundfx/libOplusSpatializerAidl.so': blob_fixup()
        .add_needed('libbase.so'),
    (
        'odm/lib64/libImageWarpMask.so',
        'odm/lib64/libaiboost_qnn_external_delegate_te.so',
        'odm/lib64/libaiboost_te.so',
        'odm/lib64/libancbase_rt_fusion.so',
        'odm/lib64/libarcsoft_long_exposure_capture.so',
        'odm/lib64/libarcsoft_long_exposure_preview.so',
        'odm/lib64/libarcsoft_videoautozoom.so',
    ): blob_fixup()
        .fix_soname(),
    (
        'odm/lib64/libAncHumanSegFigureFusion.so',
        'odm/lib64/libEIS.so',
        'odm/lib64/libEISLive.so',
        'odm/lib64/libFaceBeautyJni.so',
        'odm/lib64/libHIS.so',
        'odm/lib64/libOPAlgoCamAiBeautyFaceRetouchCn.so',
        'odm/lib64/libOPAlgoCamAiUnifySkin.so',
        'odm/lib64/libOPAlgoCamFaceBeautyCap.so',
    ): blob_fixup()
        .clear_symbol_version('AHardwareBuffer_acquire')
        .clear_symbol_version('AHardwareBuffer_allocate')
        .clear_symbol_version('AHardwareBuffer_describe')
        .clear_symbol_version('AHardwareBuffer_lock')
        .clear_symbol_version('AHardwareBuffer_lockPlanes')
        .clear_symbol_version('AHardwareBuffer_release')
        .clear_symbol_version('AHardwareBuffer_unlock'),
}  # fmt: skip

module = ExtractUtilsModule(
    'hummer',
    'oneplus',
    blob_fixups=blob_fixups,
    lib_fixups=lib_fixups,
    namespace_imports=namespace_imports,
    add_firmware_proprietary_file=True,
)

if __name__ == '__main__':
    utils = ExtractUtils.device(module)
    utils.run()
