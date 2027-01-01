Copyright (C) 2026 The Yukire Project

Device configuration for OnePlus Ace 5 Pro (`PKR110` / `hummer`)
================================================================

The OnePlus Ace 5 Pro (codenamed _"hummer"_, model `PKR110`, OPLUS project `24811`) is a flagship smartphone from OnePlus, announced and released in December 2024.

## Device specifications

| Feature | Specification |
| --- | --- |
| SoC | Qualcomm SM8750-AB Snapdragon 8 Elite (`sun`) |
| CPU | Octa-core Oryon V2 (2x 4.32 GHz Phoenix L + 6x 3.53 GHz Phoenix M), 64-bit only |
| GPU | Adreno 830 |
| Memory | 12 GB / 16 GB LPDDR5X |
| Storage | 256 GB / 512 GB / 1 TB UFS 4.0 |
| Shipped Android version | 15 (GRF Vendor API `202404`) |
| Battery | 6100 mAh non-removable, 100W SuperVOOC |
| Display | 6.78", 1264 x 2780 px (560 dpi), 120 Hz LTPO AMOLED, HDR10+, Dolby Vision |
| Rear cameras | 50 MP wide (IMX906, OIS) + 8 MP ultrawide + 2 MP macro |
| Front camera | 16 MP wide |
| Connectivity | Wi-Fi 7 (WCN7850), Bluetooth 5.4 (LE Audio), NFC (NXP SN220), Dual-SIM 5G, IR blaster |
| Biometrics & sensors | Under-display optical fingerprint, tri-state Alert Slider (AK09970) |

## Kernel

**Bring-up only.** The 7.3.2 RAM diagnostic loaded 184 modules on PKR110.
Android image checks ran in QEMU. A complete Android boot on the phone,
radio, cameras, power use and suspend remain unverified. Do not flash
the generated OTA to a daily device. It can replace `init_boot`, `xbl`,
`uefi` and `tz` even with `abl` excluded.

This device tree integrates an unmodified Strict GKI `android18-7.3` kernel (`kernel/oneplus/sm8750`) together with its out-of-tree modules (`kernel/oneplus/sm8750-modules`) and devicetrees (`kernel/oneplus/sm8750-devicetrees`) via `build/tasks/kernel_73.mk`.

The default build compiles the kernel and modules from source. It reads the compiler version from the checked-out ACK, uses the Android kernel build tools for DTC and depmod, and builds bindgen and the overlay utilities with Soong. Rust uses the Android platform selection when available, otherwise the matching ACK prebuilt or Android's stable toolchain. Updating an upstream checkout does not require changing a hard-coded DTC version in this tree.

For local iterations, set `TARGET_KERNEL_DIST_CACHE` to a validated 7.3 distribution containing `SHA256SUMS`. Unset it to return to source builds. The installer verifies the distribution and [declared file list](build/kernel_73.layout) before replacing staged outputs. If an upstream update changes the module set, review the boot dependencies and update that list together. A 7.3 kernel requires its matching vendor ramdisk and DLKM images. Do not mix it with the stock 6.6 modules.

## Proprietary blobs and firmware

Vendor blobs (`proprietary-files.txt`) and A/B firmware images (`proprietary-firmware.txt`) are extracted from official OnePlus stock ColorOS 17 OTA packages using YAAP's `tools/extract-utils`:

```bash
umask 022
cd device/oneplus/hummer
./extract-files.py /path/to/stock_ota.zip
```

When extracted with `proprietary-firmware.txt`, `extract-files.py` automatically generates SHA-1 checked `add-radio-file` rules and `AB_OTA_PARTITIONS` entries so generated OTA packages update firmware and OS atomically. The default firmware list excludes `abl.img`. The [optional stock ABL](docs/stock-abl.md) setting is specific to PKR110 17.0.0.101 CN01 and requires separate verification.

## Branch architecture (cross-ROM reuse)

This repository separates hardware enablement from ROM-specific glue using two stacked branches:

- **`aosp-17`** — 100% ROM-agnostic Android 17 hardware base (`BoardConfig.mk`, `device.mk`, `vendor.prop`/`odm.prop`/`product.prop`, `build/tasks/kernel_73.mk`, `rootdir/`, `config.fs`, `configs/` incl. BOE X2 `DisplayDeviceConfig`, `udfps/`, `sepolicy/`, stock-aligned AOSP RRO overlays, and `extract-files.py` / `proprietary-*.txt`). Any Android 17 ROM (LineageOS, crDroid, vanilla AOSP, etc.) can branch directly from `aosp-17` with only a thin product makefile layer on top.
- **`seventeen`** (default) — thin YAAP `seventeen` adapter stacked directly on top of `aosp-17` (`yaap_hummer.mk`, `AndroidProducts.mk`, YAAP `SettingsResHummer` maintainer overlay, `vendorsetup.sh`, `manifest/hummer.xml`, and temporary upstream YAAP bringup patches under `patches/`).

## Building (YAAP `seventeen`)

1. Copy [`manifest/hummer.xml`](manifest/hummer.xml) to `.repo/local_manifests/hummer.xml` and run `repo sync` (pulls this device tree, the `android18-7.3` kernel/modules/devicetrees, LineageOS `lineage-24.0` `hardware/qcom-caf/thermal` for SM8750 `IThermal@3`, LineageOS `lineage-24.0-caf-sm8750` `device/qcom/sepolicy_vndr/sm8750`, and `yaap/hardware_oneplus` for Alert Slider `KeyHandler` / `tri-state-key-calibrate`).
2. Check the [bringup patches](patches/) against your current sources. Apply only the changes still missing upstream. Run these commands at the Android root. The Android 17 policy patch restores the expected public and private attribute split while keeping the policy API checks enabled.

```bash
umask 022
patchdir="$PWD/device/oneplus/hummer/patches"
git -C hardware/qcom-caf/common apply "$patchdir"/hardware_qcom-caf_common/*.patch
git -C hardware/qcom-caf/bootctrl apply "$patchdir"/hardware_qcom-caf_bootctrl/*.patch
git -C bootable/recovery apply "$patchdir"/bootable_recovery/*.patch
git -C system/core apply "$patchdir"/system_core/*.patch
git -C system/sepolicy apply "$patchdir"/system_sepolicy/*.patch
git -C vendor/yaap apply "$patchdir"/vendor_yaap/*.patch
git -C device/qcom/sepolicy_vndr/sm8750 apply "$patchdir"/device_qcom_sepolicy_vndr_sm8750/*.patch
git -C frameworks/opt/net/wifi apply "$patchdir"/frameworks_opt_net_wifi/*.patch
git -C frameworks/base apply "$patchdir"/frameworks_base/*.patch
git -C packages/apps/Settings/YASP apply "$patchdir"/packages_apps_YASP/*.patch
git -C hardware/interfaces apply "$patchdir"/hardware_interfaces/*.patch
git -C vendor/qcom/opensource/power apply "$patchdir"/vendor_qcom_opensource_power/*.patch
```

Check the source revisions and validation steps in
[hardware notes](docs/hardware.md). The common patches cover Wi-Fi
stop handling, auto-brightness timing, Bluetooth LE Audio schemas,
QTI Power HAL hint sessions and the charger warning icon in minui.
Run `ResourcesTest.palette_transparency_keeps_rgb_stride` from
`recovery_unit_test` to verify the decoder after a recovery update.

The [ZIP test header fix](patches/bootable_recovery/0002-ziputil-test-header.patch)
is specific to the edify tests restored in YAAP recovery by `d70faf52`.
Skip it if `tests/unit/ziputil_test.cpp` is absent or already includes
`<otautil/ziputil.h>`. Run `ZipUtilTest.*` after updating that test.

YAAP's recovery battery indicator also needs the
[unit test health dependencies](patches/bootable_recovery/0003-recovery-unit-test-health.patch).
Apply this patch only when `ScreenRecoveryUI::BattMonitorThreadLoop`
is present and the test links `librecovery_ui` statically without
`libbatterymonitor` and `libhealthloop`. Build `recovery_unit_test` and
run the resource and ZIP suites after updating the recovery patches.

YAAP reads the gauge again for lock screen charging information.
The Oplus gauge reports milliamps, so [BoardConfigRom.mk](BoardConfigRom.mk)
sets `TARGET_CHARGE_RATE_MULTIPLIER` to 1000. Use the
[YAAP healthd patch](patches/system_core/0001-scale-gauge-current.patch)
with `system/core` at `35122337d18c`. It keeps the charger’s
`current_max` fallback in microamps. Skip the patch when upstream
already scales only the battery reading. Keep both changes scoped to
ROMs using this YAAP path. The separate AIDL current conversion in
[HummerHealth.h](health/HummerHealth.h) still applies.

Run `battery_monitor_test` on an Android test guest. For a simulated
3 A charge at 4 V, expect 3000 mA on the lock screen and a calculated
12 W. With the battery current node missing, a charger limit of
1500000 µA should report 1500 mA. These fields describe the displayed
estimate and do not set the charger's operating limits.

The YAAP `frameworks/base` series was verified on `7e35cbfbe9`. Patch
[0001](patches/frameworks_base/0001-global-auto-brightness-debounce.patch)
is shared with the AOSP device tree. Patch
[0002](patches/frameworks_base/0002-restore-user-saturation.patch)
requires YAAP's `UserSaturationTintController`. It preserves color inversion
when the system restores a saved saturation level at startup. A clean
YAAP checkout takes both patches. If 0001 is already present, apply only
0002. Skip 0002 on platforms without this controller.

The [YASP slider fix](patches/packages_apps_YASP/0001-rebind-color-sliders.patch)
applies to the nested `packages/apps/Settings/YASP` repository at
`25ce5d21ae`. It keeps recycled sliders from writing another preference.
To check a build, set distinct RGB values, scroll between those controls,
saturation and temperature, rotate the screen, then reopen Colors.
Each adjustment should retain its own value.

3. On memory-limited hosts, the following optional patches stream Ninja and Android.mk output and let the Go runtime settings reach Soong. They affect host tools only. The example was tested with about 27 GiB RAM and disk-backed swap. Go's memory limit is a soft target. Keep headroom for the desktop, filesystem cache and other build processes.

```bash
umask 022
patchdir="$PWD/device/oneplus/hummer/patches"
git -C build/blueprint apply "$patchdir"/build_blueprint/*.patch
git -C build/soong apply "$patchdir"/build_soong/*.patch
git -C build/make apply "$patchdir"/build_make/*.patch
export GOMEMLIMIT=20GiB GOGC=32 GOMAXPROCS=5
```

The patches keep bootstrap environment assignments in a stable order. Use decimal `GOGC` or `off` and express `GOMEMLIMIT` as `off`, bytes, or an integer with a `B`, `KiB`, `MiB`, `GiB` or `TiB` suffix. The host Go runtime may reject malformed settings before Soong starts. Generated makefiles honor the process umask. A failed translation leaves the last complete makefile in place and returns an error.

The optional Make patch keeps the minute in `ro.yaap.fingerprint` from triggering a full Soong analysis on each build. Products with artifact path requirements still pass both system property lists to fsgen. All products continue to generate `build.prop` from the current values in `soong_extra_config.mk`. When updating the platform, check for new consumers of `ProductSystemProperties` and `ProductSystemDefaultProperties` before applying this patch.

4. Extract the matched vendor, ODM and firmware files as described above, then run a source build. The example puts temporary files on disk and limits both Ninja and the nested kernel build. Adjust job counts for your host.

```bash
umask 022
unset TARGET_KERNEL_DIST_CACHE
export TMPDIR="$PWD/out/soong/.temp" KERNEL_73_JOBS=5
mkdir -p "$TMPDIR"
source build/envsetup.sh
lunch yaap_hummer-cp2a-userdebug
m -j5 yaap
```

For a kernel-only iteration use `m -j5 kernel_73`. After the full build, run these checks at the Android root. The libmodprobe test exercises the Android dependency loader without inserting a module.

```bash
umask 022
tests=device/oneplus/hummer/build/tests
bash "$tests/check_modprobe.sh" "$ANDROID_PRODUCT_OUT"
bash "$tests/check_boot_init.sh"
bash "$tests/check_kernel_vintf.sh"
bash "$tests/check_display.sh"
export TEST_KERNEL_DIST="$ANDROID_PRODUCT_OUT/obj/KERNEL_73_BUILD/dist"
export TEST_THERMAL_PROFILE=qcom
export KERNEL_OPENSSL="$PWD/prebuilts/build-tools/linux-x86/bin/openssl"
python3 -B -m unittest discover -s "$tests" -p 'test_*.py'
python3 -B "$tests/check_vendor.py" "$ANDROID_PRODUCT_OUT"
(
    set -euo pipefail
    target="$ANDROID_PRODUCT_OUT/obj/PACKAGING/target_files_intermediates/yaap_hummer-target_files"
    mapfile -t versions < <(sed -n 's/^ro\.yaap\.version=//p' "$target/SYSTEM/build.prop")
    [[ ${#versions[@]} == 1 ]] || exit 1
    version=${versions[0]}
    [[ $version =~ ^[[:alnum:]_.+-]+$ ]] || exit 1
    package="$ANDROID_PRODUCT_OUT/YAAP-$version.zip"
    [[ -f "$package" ]] || exit 1
    cert=$(sed -n 's/^default_system_dev_certificate=//p' "$target/META/misc_info.txt")
    [[ -n "$cert" && -f "$cert.x509.pem" ]] || exit 1
    "$ANDROID_HOST_OUT/bin/check_ota_package_signature" "$cert.x509.pem" "$package" || exit 1
    python3 -B "$tests/check_ota.py" --target-files "$target" --readback "$package"
)
```

The CPU replay uses qemu-aarch64 and the Android shell from this build. The package name comes from `ro.yaap.version` in the target files, so earlier builds can stay in the product directory. The signature command verifies the package and its update payload with the local development certificate. The package check expects a full local A/B OTA and matching unzipped target files. Run it before starting another build. It checks the payload and firmware against the build inputs, unpacks the boot images and EROFS module partitions, and verifies the installed process group and Sun CPU policies. It also checks the mmd feature flag, boot triggers, zram module order and compression backend against the settings in `device.mk`. Adjust the settings there when tuning a build. The optional `--readback` step reconstructs every partition from the payload with AOSP's single-threaded extractor. Allow space for a second set of images in the output tree.

AVB follows the platform defaults for each variant. The check rejects nonzero top-level flags in user and userdebug packages and verifies the descriptor chain against the keys carried in the images. Local development builds use test keys. AVB consistency alone establishes neither OEM trust nor suitability for installation.

For an existing checkout, rerun the extraction step when the device's blob list or fixups change. The stock `cgroups.json` truncates the memory hierarchy above the per-process groups. Android supplies the controller definitions and foreground CPU weights. Qualcomm's Sun scripts still choose the governor for known topologies and apply the corresponding frequency and bus settings. If cpufreq is still probing, the selector keeps the active governor and lifts the same boot-time idle restriction as the Sun profiles when the control is available. Android's mmd owns zram0.

## Status

- **Build coverage** includes the full YAAP `seventeen` (`android-17.0.0_r1` / `cp2a`) A/B OTA package (`boot`, `dtbo`, `init_boot`, `vendor_boot`, `recovery`, `system`, `system_dlkm`, `system_ext`, `product`, `vendor`, `vendor_dlkm`, `odm`, `vbmeta*`, plus 30 matched stock A/B firmware partitions). Checks cover VINTF, SEPolicy (`sepolicy_neverallows`, `sepolicy_test`, `treble_sepolicy_tests`, 120/120 vendor/odm HALs labeled), `host_init_verifier`, and ELF dependency checks.
- **Device configuration** includes curated stock `vendor`/`odm`/`product` properties, complete SM8750 `ueventd.rc` (incl. `firmware_directories`), `/vendor/etc/init/init.hummer.rc`, a port-zero display profile and framework brightness resources, optical UDFPS `UdfpsExtension` (`0x41000033` / `0x41000005`), Alert Slider `KeyHandler` + `tri-state-key-calibrate`, and native SM8750 + OPLUS ODM SEPolicy. The earlier RAM diagnostic tested a limited module set. Repeat device checks when the boot drivers change. See [common hardware checks](docs/hardware.md) for refresh policy, Wi-Fi resources and kernel cache updates.
