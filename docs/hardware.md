# PKR110 hardware for Android 17

The `aosp-17` branch holds the device configuration for OnePlus Ace 5 Pro
(`hummer`, 24811, Snapdragon 8 Elite, SM8750 `sun`). Keep changes that
apply to all products here. A product branch merges this branch and adds
its own lunch targets, branding, packaging, platform policy and overlays.

## Integrating a product

Use `device/oneplus/hummer` for this tree. Define `AndroidProducts.mk` and
a product makefile on the product branch. A 64-bit telephony product can
start with the following inheritance order.

```make
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit_only.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base_telephony.mk)
$(call inherit-product, device/oneplus/hummer/device.mk)

PRODUCT_NAME := example_hummer
PRODUCT_DEVICE := hummer
PRODUCT_BRAND := OnePlus
PRODUCT_MODEL := PKR110
PRODUCT_MANUFACTURER := OnePlus
```

Add the distribution's common product configuration and release settings
according to its own build rules. Board-specific product hooks belong in
`BoardConfigRom.mk`, included at the end of [BoardConfig.mk](../BoardConfig.mk).
Keep distribution-only SELinux mappings with that hook. The common device
tree does not define a lunch target.

### Inputs to check in the Android source tree

| Path | Purpose |
| --- | --- |
| `kernel/oneplus/sm8750` | Android common kernel, `android18-7.3`, 4 KiB pages |
| `kernel/oneplus/sm8750-modules` | Matching out-of-tree sources, staging and verification |
| `kernel/oneplus/sm8750-devicetrees` | SM8750 and project 24811 DT sources |
| `hardware/qcom-caf/{common,bootctrl,thermal,wlan}` | Common product rules, boot control, thermal and Wi-Fi support |
| `device/qcom/{sepolicy,sepolicy_vndr/sm8750}` | Platform and `sun` vendor policy |
| `vendor/qcom/opensource/{dataservices,power,usb}` | Soong imports and device HALs |
| `hardware/oneplus` | Optional alert slider key handler and calibration |
| `tools/extract-utils`, `vendor/oneplus/hummer` | Extraction utilities and generated device-specific inputs |

Use the matching public ColorOS 17 PKR110 full OTA for [extraction](../extract-files.py).
Run extraction again when the proprietary lists or library fixups change.
The vendor audio core and its plug-ins must be tested together. The
`_hummer` dependencies retain their private names to avoid replacing
platform libraries. Each plug-in using the vendor StreamSwitcher also
needs a direct dependency on `libaudioutils_hummer.so`. Otherwise the
linker can resolve SoundDose to the platform MelProcessor with a different
object layout. Check the five providers with the Hummer audio VM test
after extraction. Keep the extracted contents outside source control.

## Kernel and thermal choices

The Android build must pick up [kernel_73.mk](../build/tasks/kernel_73.mk).
The rule selects tools from the checked-out ACK and Android build, then
validates the distribution and [layout](../build/kernel_73.layout).
Source builds are the default. For a local cache set
`TARGET_KERNEL_DIST_CACHE` to an already verified dist directory. Clear
the variable for a source build. Review layout changes alongside vendor
ramdisk, recovery and DLKM module ordering. Use the same 7.3 build for
all of them. Stock 6.6 recovery modules are incompatible.

The default Android product uses `KERNEL_73_THERMAL_PROFILE=qcom` for the
SM8750 QCOM thermal HAL. Set `HUMMER_THERMAL_PROFILE=qcom` when preparing
a standalone dist for this product. The standalone kernel also has a
`board` profile. Verify the policy requested by the product before
switching profiles. The Health implementation expects Oplus charger v2
battery current in discharge-positive mA and exports charge-positive µA.
Recheck that assumption when changing the fuel gauge or power driver.

## Offline validation

Run from the Android root after building the chosen product. Set `ota`
to the locally produced package. The tests use the Android host tools and
local build output. The optional VM executable is excluded from images.

```bash
umask 022
tests=device/oneplus/hummer/build/tests
export TEST_KERNEL_DIST="$ANDROID_PRODUCT_OUT/obj/KERNEL_73_BUILD/dist"
export TEST_THERMAL_PROFILE=qcom
export KERNEL_OPENSSL="$PWD/prebuilts/build-tools/linux-x86/bin/openssl"
python3 -B -m unittest discover -s "$tests" -p 'test_*.py'
bash "$tests/check_modprobe.sh" "$ANDROID_PRODUCT_OUT"
bash "$tests/check_boot_init.sh"
bash "$tests/check_kernel_vintf.sh"
bash "$tests/check_display.sh"
python3 -B "$tests/check_ota.py" --readback "$ota"
m hummer_health_vm_test
```

Use `kernel/oneplus/sm8750-modules/build/ramtest/README.md` for the QEMU
tests. The VM uses read-only system, vendor and ODM disks and synthetic
battery readings. It does not validate modem, display, touch, charging
hardware, thermal limits or access to user data.

A full A/B package includes firmware and `init_boot`. Never treat the
package as a transient test image. Passing offline checks alone cannot
establish that a hardware boot will preserve user data or bootloader access.
