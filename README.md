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

When extracted with `proprietary-firmware.txt`, `extract-files.py` automatically generates SHA-1 checked `add-radio-file` rules and `AB_OTA_PARTITIONS` entries so generated OTA packages update firmware and OS atomically. `abl.img` is commented out by default because stock ColorOS 17 `abl.img` disables hardware fastboot on project `24811`.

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
git -C system/sepolicy apply "$patchdir"/system_sepolicy/*.patch
git -C vendor/yaap apply "$patchdir"/vendor_yaap/*.patch
git -C device/qcom/sepolicy_vndr/sm8750 apply "$patchdir"/device_qcom_sepolicy_vndr_sm8750/*.patch
```

3. On memory-limited hosts, the following optional patches stream Ninja and Android.mk output and let the Go runtime settings reach Soong. They affect host tools only. The example was tested with about 27 GiB RAM and disk-backed swap. Go's memory limit is a soft target. Keep headroom for the desktop, filesystem cache and other build processes.

```bash
umask 022
patchdir="$PWD/device/oneplus/hummer/patches"
git -C build/blueprint apply "$patchdir"/build_blueprint/*.patch
git -C build/soong apply "$patchdir"/build_soong/*.patch
export GOMEMLIMIT=20GiB GOGC=32 GOMAXPROCS=5
```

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
```

## Status

- **Build & verification**: Full YAAP `seventeen` (`android-17.0.0_r1` / `cp2a`) A/B OTA package (`boot`, `dtbo`, `init_boot`, `vendor_boot`, `recovery`, `system`, `system_dlkm`, `system_ext`, `product`, `vendor`, `vendor_dlkm`, `odm`, `vbmeta*`, plus 30 matched stock A/B firmware partitions) builds cleanly with passing VINTF, SEPolicy (`sepolicy_neverallows`, `sepolicy_test`, `treble_sepolicy_tests`, 120/120 vendor/odm HALs labeled), `host_init_verifier`, and ELF dependency checks.
- **Offline bringup completed**: Curated stock `vendor`/`odm`/`product` properties, complete SM8750 `ueventd.rc` (incl. `firmware_directories`), `/vendor/etc/init/init.hummer.rc`, BOE X2 `AA590_P_3_A0020` `DisplayDeviceConfig` + HBM calibration, optical UDFPS `UdfpsExtension` (`0x41000033` / `0x41000005`), Alert Slider `KeyHandler` + `tri-state-key-calibrate`, and native SM8750 + OPLUS ODM SEPolicy. Real-device boot and peripheral regression will proceed once bootloader unlock is available.
