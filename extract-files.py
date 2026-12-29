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


def enable_firmware_requests(ctx, file, file_path, *args, **kwargs):
    # PAS autostarts the DSPs as soon as vendor.modprobe loads the driver.
    path = Path(file_path)
    lines = path.read_text().splitlines(keepends=True)
    commands = [line.strip() for line in lines]
    loader = 'write /proc/sys/kernel/firmware_config/force_sysfs_fallback 1'
    start = 'start vendor.modprobe'
    if commands.count(loader) != 1 or commands.count(start) != 1:
        raise ValueError('review Qualcomm firmware loader and module ordering')
    first, last = sorted((commands.index(start), commands.index(loader)))
    if any(cmd.startswith(('on ', 'service ')) for cmd in commands[first:last]):
        raise ValueError('firmware loader and vendor.modprobe use different init actions')
    if commands[first] == start:
        lines.insert(first, lines.pop(last))
        path.write_text(''.join(lines))


def order_firmware_actions(ctx, file, file_path, *, charger=False, **kwargs):
    # ueventd retries missing requests until init receives firmware_mounts_complete.
    path = Path(file_path)
    original = text = path.read_text()
    wait = '    wait_for_prop vendor.all.modules.ready 1\n'
    if charger:
        mount = '    mount_all /vendor/etc/charger_fw_fstab.qti --early\n'
        init = 'on init && property:ro.boot.mode=charger\n'
        mode = '    write /sys/kernel/cnss/charger_mode 1\n'
        ready = '        wait /sys/kernel/cnss/fs_ready\n'
        if any(text.count(cmd) != 1 for cmd in (
            init, mount, mode, ready, '        write /sys/kernel/cnss/fs_ready 1\n',
        )):
            raise ValueError('review Sun charger and Wi-Fi cold boot actions')
        changes = (
            (init + wait + mount, init + mount + '    trigger firmware_mounts_complete\n'),
            (mode, '    wait /sys/kernel/cnss/charger_mode\n' + mode),
            # A charger-only start must not start calibration or require /data.
            ('    on property:ro.boot.product.vendor.sku=sun\n',
             'on boot\n        # Reset charger mode before normal WLAN calibration.\n'),
            (ready, ready + '        write /sys/kernel/cnss/charger_mode 0\n'),
        )
    else:
        changes = ((
            'on post-fs-data\n' + wait,
            'on early-boot && property:init.svc.vendor.modprobe=running\n'
            '    wait_for_prop init.svc.vendor.modprobe stopped\n',
        ),)
    for before, after in changes:
        if text.count(after) == 1 and text.count(before) == after.count(before):
            continue
        if text.count(before) != 1 or after in text:
            raise ValueError(f'review firmware init ordering in {file_path}')
        text = text.replace(before, after)
    if wait in text:
        raise ValueError(f'early module wait still present in {file_path}')
    if text != original:
        path.write_text(text)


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


def use_android_cgroups(ctx, file, file_path, *args, **kwargs):
    # Android mounts memcg v2. ACK's CPU controller has no WALT extensions.
    path = Path(file_path)
    text = path.read_text()
    fixed = re.sub(
        r'(?m)^[ \t]*(?:'
        r'# (?:Create cgroup mount point for memory|update scheduler tunables)|'
        r'(?:mkdir|write|chown root system|chmod 0660) /sys/fs/cgroup/memory/bg'
        r'(?:/(?:memory\.swappiness|memory\.move_charge_at_immigrate|tasks))?(?: [^\n]+)?|'
        r'write /proc/sys/kernel/sched_boost [01]|'
        r'write /dev/cpuctl/(?:foreground|background|top-app)/cpu\.uclamp\.'
        r'(?:sched_boost_no_override|colocate) [01]'
        r')\n', '', text,
    )
    if text != fixed:
        path.write_text(fixed)


def init_service(lines, name):
    starts = [i for i, line in enumerate(lines) if line.split()[:2] == [b'service', name]]
    if len(starts) != 1:
        return None
    start = starts[0]
    end = start + 1
    while end < len(lines) and not re.match(rb'\s*(?:on|import|service)\s', lines[end]):
        end += 1
    # Preserve comments introducing the next action, even after a blank line.
    while end > start and not lines[end - 1].partition(b'#')[0].strip():
        end -= 1
    return slice(start, end)


def dedupe_hummer_init(root):
    def read(path):
        if path.is_symlink() or not path.is_file():
            return []
        return path.read_bytes().splitlines(keepends=True)

    init = root / 'vendor/etc/init'
    board = init / 'hw/init.qcom.rc'
    original = read(board)
    lines = original.copy()

    def drop_duplicate(name, path):
        direct = read(init / path)
        old = init_service(lines, name)
        new = init_service(direct, name)
        if old is None or new is None:
            return
        section = lines[old]
        if name == b'loc_launcher':
            section[0] = section[0].replace(b' /system/vendor/bin/loc_launcher\n',
                                            b' /vendor/bin/loc_launcher\n')
        if section == direct[new]:
            if lines[old.stop:old.stop + 1] == [b'\n']:
                del lines[old.stop]
            del lines[old]

    drop_duplicate(b'loc_launcher', 'loc-launcher.rc')
    drop_duplicate(b'time_daemon', 'init.time_daemon.rc')
    if (b'import /vendor/etc/init/hw/init.target.rc\n' in lines and
            b'import /vendor/etc/init/hw/init.qti.kernel.rc\n' in read(init / 'hw/init.target.rc')):
        drop_duplicate(b'vendor.msm_irqbalance', 'hw/init.qti.kernel.rc')

    # Android scans /odm/etc/init directly. Its hw subdirectory needs one import.
    bt = b'import /odm/etc/init/init.oplus.bt.rc\n'
    display = b'import /odm/etc/init/hw/init.oplus.display.rc\n'
    if lines.count(bt) == 1 and read(root / 'odm/etc/init/init.oplus.bt.rc'):
        lines.remove(bt)
    if lines.count(display) == 2 and read(root / 'odm/etc/init/hw/init.oplus.display.rc'):
        del lines[lines.index(display, lines.index(display) + 1)]
    if lines != original:
        board.write_bytes(b''.join(lines))


def match_sun_vp9_points(ctx, file, file_path, *args, **kwargs):
    # Preserve up to 120 fps for smaller frames within the 2,211,840 blocks/s limit.
    def update(match):
        codec = match.group()
        if '<!--' in codec or not all(limit in codec for limit in (
            '<Limit name="block-size" value="16x16" />',
            '<Limit name="blocks-per-second" min="36" max="2211840" />',
            '<Limit name="frame-rate" range="1-120" />',
        )):
            return codec
        return re.sub(
            r'(<Limit name="performance-point-(?:3840|4096)x2160") value="120"',
            r'\1 range="60-120"', codec,
        )

    path = Path(file_path)
    text = path.read_text()
    fixed = re.sub(
        r'(?s)<!--.*?-->|<MediaCodec name="c2\.qti\.vp9\.decoder(?:\.low_latency)?" '
        r'type="video/x-vnd\.on2\.vp9"\s*>.*?</MediaCodec>', update, text,
    )
    if text != fixed:
        path.write_text(fixed)


blob_fixups: blob_fixups_user_type = {
    # libvintf ignores the HIDL transport on this local AIDL instance.
    'odm/etc/vintf/manifest/manifest_oplus_nfc_aidl.xml': blob_fixup()
        .regex_replace(
            r'(<hal format="aidl">[ \t]*\r?\n[ \t]*<name>vendor\.oplus\.hardware\.nfc</name>[ \t]*\r?\n)'
            r'[ \t]*<transport>hwbinder</transport>[ \t]*\r?\n',
            r'\1',
        ),
    (
        'vendor/etc/media_codecs.xml',
        'vendor/etc/media_codecs_sun.xml',
    ): blob_fixup().call(match_sun_vp9_points),
    'vendor/etc/init/hw/init.qcom.rc': blob_fixup()
        .call(use_android_cgroups)
        .regex_replace(r'(?m)^[ \t]*import[ \t]+/odm/etc/init/hw/init\.oplus\.wifi\.rc[ \t]*(?:\r?\n|\Z)', ''),
    'vendor/etc/init/hw/init.qti.kernel.rc': blob_fixup()
        .call(enable_firmware_requests)
        .call(use_android_cgroups),
    'vendor/bin/init.kernel.post_boot-memory.sh': blob_fixup().call(use_android_zram),
    # Use the board name only while socinfo has no ID for the post-boot selector.
    'vendor/bin/init.kernel.post_boot.sh': blob_fixup()
        .regex_replace(
            r'(?m)^case "\$platformid" in\n\t"618"\|"639"\)',
            'case "${platformid:-$(getprop ro.board.platform)}" in\n\t"618"|"639"|"sun")',
        )
        .regex_replace(
            r'(?m)^if \[ \$version_mode != "release" \]; then$',
            'if [ -n "$version_mode" ] && [ "$version_mode" != "release" ]; then',
        ),
    # Do not trigger the debug powersave fallback when cpufreq is still probing.
    'vendor/bin/init.kernel.post_boot-sun.sh': blob_fixup()
        # Retain system/core/rootdir's shares for foreground and top-app.
        .regex_replace(
            r'(?m)^(?:#config (?:fg and top|sstop and ssfg) cpu shares|'
            r'echo [0-9]+ > /dev/cpuctl/(?:top-app|foreground|sstop|ssfg)/cpu\.shares)\n',
            '',
        )
        .regex_replace(
            # Release the boot-time idle restriction like all three Sun variants.
            r'(?m)^([ \t]+)(?:fallback_setting|: # Keep the current governor on unknown topologies)[ \t]*$',
            r'\1if [ -e /sys/devices/system/cpu/qcom_lpm/parameters/sleep_disabled ]; then\n'
            r'\1\techo N > /sys/devices/system/cpu/qcom_lpm/parameters/sleep_disabled\n'
            r'\1fi',
        ),
    (
        'vendor/bin/init.kernel.post_boot-sun_default_6_2.sh',
        'vendor/bin/init.kernel.post_boot-sun_6_1.sh',
        'vendor/bin/init.kernel.post_boot-sun_5_2.sh',
    ): blob_fixup()
        .regex_replace(
            r'(?m)^([ \t]*)((?:echo 1 > |chown system system )'
            r'(/proc/(?:sys/kernel/sched_pelt_multiplier|oplus_cl/cl_glthread|'
            r'oplus_scheduler/sched_assist/silver_perf_core)))$',
            r'\1if [ -e \3 ]; then \2; fi',
        ),
    'vendor/etc/init/hw/init.qti.kernel.target.rc': blob_fixup().call(order_firmware_actions),
    'vendor/etc/init/hw/init.target.rc': blob_fixup().call(order_firmware_actions, charger=True),
    # Keep /data/vendor/ipa for IPACM filters without starting an absent diagnostic binary.
    'vendor/etc/init/ipacm-diag.rc': blob_fixup()
        .regex_replace(
            r'(?m)^service vendor\.ipacm-diag /system/vendor/bin/ipacm-diag\r?\n'
            r'    class main\r?\n    user radio\r?\n'
            r'    socket ipacm_log_file dgram 660 radio radio\r?\n'
            r'    group radio diag oem_2901(?:\r?\n)?\Z',
            '',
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
    # Keep the original StreamSwitcher and Bluetooth V4 ABI private to the OPLUS plug-ins.
    (
        'odm/lib64/hw/libvirtualaudio.so',
        'odm/lib64/libaudiobinauralrecord.so',
        'vendor/lib64/hw/android.hardware.bluetooth.audio_sw.so',
        'vendor/lib64/hw/libaudiocorehal.default.so',
        'vendor/lib64/hw/libaudiocorehal.qti.so',
    ): blob_fixup()
        .replace_needed('libaudioserviceexampleimpl.so', 'libaudioserviceexampleimpl_hummer.so')
        .replace_needed('libaudioutils.so', 'libaudioutils_hummer.so'),
    'vendor/lib64/libaudioserviceexampleimpl_hummer.so': blob_fixup()
        .fix_soname()
        .replace_needed('libaudioutils.so', 'libaudioutils_hummer.so')
        .replace_needed('android.hardware.bluetooth.audio-impl.so', 'android.hardware.bluetooth.audio-impl_hummer.so')
        .replace_needed('libbluetooth_audio_session_aidl.so', 'libbluetooth_audio_session_aidl_hummer.so'),
    'vendor/lib64/android.hardware.bluetooth.audio-impl_hummer.so': blob_fixup()
        .fix_soname()
        .replace_needed('libbluetooth_audio_session_aidl.so', 'libbluetooth_audio_session_aidl_hummer.so'),
    (
        'vendor/lib64/libaudioutils_hummer.so',
        'vendor/lib64/libbluetooth_audio_session_aidl_hummer.so',
    ): blob_fixup()
        .fix_soname(),
    'odm/lib64/liboprec_audrec.so': blob_fixup()
        .add_needed('libm.so'),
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
module.add_postprocess_fn(
    lambda _: dedupe_hummer_init(Path(module.vendor_path) / 'proprietary')
)


if __name__ == '__main__':
    utils = ExtractUtils.device(module)
    utils.run()
