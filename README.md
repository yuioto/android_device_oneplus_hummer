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

- **Clean one-shot build (default)**: Built automatically from source during standard AOSP/YAAP `m` / `mka` invocations with no prebuilt kernel binaries tracked in Git.
- **Optional local cache**: Developers iterating locally may export `TARGET_KERNEL_DIST_CACHE=/path/to/dist` to reuse a locally built kernel dist directory.

## Proprietary blobs and firmware

Vendor blobs (`proprietary-files.txt`) and A/B firmware images (`proprietary-firmware.txt`) are extracted from official OnePlus stock ColorOS 17 OTA packages using YAAP's `tools/extract-utils`:

```bash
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
2. Apply any temporary upstream bringup patches from [`patches/`](patches/) that have not yet been merged upstream (the `build/soong` patch is optional for build hosts with <= 32 GiB RAM):

```bash
git -C hardware/qcom-caf/common apply ../../device/oneplus/hummer/patches/hardware_qcom-caf_common/0001-common-add-SM8750-sun-to-UM_6_6_FAMILY.patch
git -C system/sepolicy apply ../../device/oneplus/hummer/patches/system_sepolicy/0001-sepolicy-fix-android-17-attributes-freeze-mismatch.patch
git -C vendor/yaap apply ../../device/oneplus/hummer/patches/vendor_yaap/0001-sepolicy-move-pixel-coredomain-sepolicy-to-system_ext.patch
git -C device/qcom/sepolicy_vndr/sm8750 apply ../../../../device/oneplus/hummer/patches/device_qcom_sepolicy_vndr_sm8750/0001-sepolicy-drop-isolated_compute_app-sysfs-rules-for-Android-17.patch
# Optional (for <= 32 GiB hosts with GOMEMLIMIT/GOGC):
git -C build/soong apply ../../device/oneplus/hummer/patches/build_soong/0001-soong-pass-through-GOGC-and-GOMEMLIMIT.patch
```

3. Extract proprietary vendor/odm blobs and matched A/B firmware from a stock ColorOS 17 OTA package, then build (set `TMPDIR` on disk if `/tmp` is a small tmpfs):

```bash
source build/envsetup.sh
lunch yaap_hummer-cp2a-userdebug
export TMPDIR="$PWD/out/soong/.temp"
mkdir -p "$TMPDIR"
mka yaap
```

## Status

- **Build & verification**: Full YAAP `seventeen` (`android-17.0.0_r1` / `cp2a`) A/B OTA package (`boot`, `dtbo`, `init_boot`, `vendor_boot`, `recovery`, `system`, `system_dlkm`, `system_ext`, `product`, `vendor`, `vendor_dlkm`, `odm`, `vbmeta*`, plus 30 matched stock A/B firmware partitions) builds cleanly with passing VINTF, SEPolicy (`sepolicy_neverallows`, `sepolicy_test`, `treble_sepolicy_tests`, 120/120 vendor/odm HALs labeled), `host_init_verifier`, and ELF dependency checks.
- **Offline bringup completed**: Curated stock `vendor`/`odm`/`product` properties, complete SM8750 `ueventd.rc` (incl. `firmware_directories`), `/vendor/etc/init/init.hummer.rc`, BOE X2 `AA590_P_3_A0020` `DisplayDeviceConfig` + HBM calibration, optical UDFPS `UdfpsExtension` (`0x41000033` / `0x41000005`), Alert Slider `KeyHandler` + `tri-state-key-calibrate`, and native SM8750 + OPLUS ODM SEPolicy. Real-device boot and peripheral regression will proceed once bootloader unlock is available.
