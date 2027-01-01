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

### IMS capabilities

Products that already supply and select a working Android ImsService can
restore the previous IMS, VoLTE, video calling and Wi-Fi calling declarations
by adding the following line to their product makefile after device.mk.

```make
$(call inherit-product, device/oneplus/hummer/ims.mk)
```

The fragment only supplies the feature XML and three framework resources.
Use it when all three device capabilities apply. Products with their own
capability declarations can keep those instead. Provide the service package
selection, media support and matching radio interfaces separately. Check
both current and compat ImsService declarations when integrating a vendor
stack. Leave the fragment out of products without a provider.

### Inputs to check in the Android source tree

| Path | Purpose |
| --- | --- |
| `kernel/oneplus/sm8750` | Android common kernel, `android18-7.3`, 4 KiB pages |
| `kernel/oneplus/sm8750-modules` | Matching out-of-tree sources, staging and verification |
| `kernel/oneplus/sm8750-devicetrees` | SM8750 and project 24811 DT sources |
| `hardware/qcom-caf/{common,bootctrl,thermal,wlan}` | Common product rules, boot control, thermal and Wi-Fi support |
| `frameworks/opt/net/wifi` | Driver state control through `/dev/wlan` |
| `device/qcom/{sepolicy,sepolicy_vndr/sm8750}` | Platform and `sun` vendor policy |
| `vendor/qcom/opensource/{dataservices,power,usb}` | Soong imports and device HALs |
| `hardware/oneplus` | Optional alert slider key handler and calibration |
| `tools/extract-utils`, `vendor/oneplus/hummer` | Extraction utilities and generated device-specific inputs |

Android 17 declares the Codec2 `IComponentStore/default2` instance in
`system/sepolicy/private/service_contexts`. If SM8750 vendor policy also
declares it with the same `hal_codec2_service` type, apply the
[duplicate label patch](../patches/device_qcom_sepolicy_vndr_sm8750/0002-sepolicy-use-platform-codec2-default2-label.patch)
under `device/qcom/sepolicy_vndr/sm8750`. Skip it if the platform lacks
the entry or the vendor copy has already been removed. The service and
its device manifest stay in place.

On Android 17 r1 and r2, apply the [Wi-Fi stop fix](../patches/frameworks_opt_net_wifi/0001-wifi-stop-before-ready.patch)
under `frameworks/opt/net/wifi` if the state-only HAL still skips OFF when
`wlan.driver.status` is unset. A start can be cancelled before the first
chip configuration publishes that property. The driver expects ON and
OFF through `/dev/wlan`. The board requests no firmware path change
for STA, AP or P2P. The generic `/sys/module/wlan/parameters/fwpath` does not
belong to the Peach v2 module.

Run `build/tests/test_wifi_state.py` with `ANDROID_BUILD_TOP` pointing
to the platform. It checks cancellation, regular stops and retry after
failed writes using a simulated control node and property store.

Android 17 reads hardware PNO and 802.11ac hotspot support from
`com.android.wifi.resources`. The [Wi-Fi overlay](../overlay/WifiResHummer/res/values/config.xml)
uses the same names and values as the PKR110 Android 17 product. Run
`build/tests/test_wifi_overlay.py` against the matching Wi-Fi checkout
when updating the module. Both features still require support from the
driver and firmware. Verify reconnection with the screen off and actual
hotspot operation on hardware.

For the QTI Power HAL at `0ff2f721ec01df8ef574e33c781d95eebc3a5feb`,
review the [Power HAL patches](../patches/vendor_qcom_opensource_power/)
against `vendor/qcom/opensource/power`. Patch 4 builds on the pause
handling in patch 3. Patch 5 matches Android 17's frozen V7 power
interface. Recheck the linked provider version when changing branches.
Patches 6 through 8 retain the timed interaction fallback if worker
creation fails, keep the previous boost when its replacement fails
and make repeated expensive-rendering requests idempotent. They leave
the duration limits, performance profiles and thermal policy unchanged.
For a clean checkout at the revision above, run from the Android root.

```sh
(
set -e
umask 022
power=vendor/qcom/opensource/power
series="$PWD/device/oneplus/hummer/patches/vendor_qcom_opensource_power"
for change in "$series"/*.patch
do
    git -C "$power" apply --check "$change"
    git -C "$power" apply "$change"
done
)
```

If part of the series is present, start with the first missing change.
The vendor image check compares the QTI provider's direct AIDL dependency
with its IPower/default declaration. Verify the runtime interface version
and distinct, stable session IDs over Binder as well. The host regression
in `build/tests/test_power_state.py` exercises the actual QTI worker with
a local idle-state file and a simulated perf backend. It requires the
patched source tree, a host C compiler and the platform power headers.

Check that the aggregate support masks match individual queries and
that cancelled interactions and paused sessions release their requests.
The platform may lack WALT task load boost support. Measure scheduling,
frame timing, thermal behaviour and power on the running system.

Use the matching public ColorOS 17 PKR110 full OTA for [extraction](../extract-files.py).
Run extraction again when the proprietary lists or library fixups change.
The Sun perf2 HAL also needs the Snapdragon Services process. The client
library alone lets perf2 start but leaves it waiting for
`ISnapdragonServices/default`. Extract the executable, init script and
device manifest together. The image check verifies the provider and
client dependencies, manifest version, init identity and Binder label.
Check the running services for repeated lookup failures before measuring
frame timing and energy use.

The vendor audio core and its plug-ins must be tested together. The
`_hummer` dependencies retain their private names to avoid replacing
platform libraries. Each plug-in using the vendor StreamSwitcher also
needs a direct dependency on `libaudioutils_hummer.so`. Otherwise the
linker can resolve SoundDose to the platform MelProcessor with a different
object layout. Check the five providers with the Hummer audio VM test
after extraction. Keep the extracted contents outside source control.

The stock camera extension XML points to a missing implementation JAR.
Leave the optional platform proxy in place. To enable camera extensions
on another product, provide a working Camera2 extension service or OEM
library and set `ro.camerax.extensions.enabled=true` on that product.
Check the reported modes with the physical cameras. AOSP's Cuttlefish
extension samples emulate effects and are unsuitable for this check.

### Device-specific checks after extraction

- Re-extract the init scripts when updating an older vendor tree. Regenerating
  makefiles alone skips extraction postprocessing. Android loads the QCOM
  hardware scripts through imports and also scans the top level of each
  partition's init directory. Keep the location launcher and time daemon
  in their own files, IRQ balancing in `hw/init.qti.kernel.rc`, the Bluetooth
  script in the ODM scan and one explicit display import. Run
  `build/tests/test_boot_fixups.py` with `ANDROID_BUILD_TOP` set. When
  changing firmware, check imports too. The host init verifier normally
  skips imported files.
- Keep project ID `24811` in product.prop. The fingerprint and NFC
  services look up `ro.separate.soft`. The exact system_ext context
  makes this a read-only build property. Verify the project mapping and
  the matching NFC configuration in the assembled images. Do not start
  the NFC or biometric services in an alternate phone boot to test this.
- The platform and QTI Bluetooth HAL both reference
  `persist.bluetooth.finder.supported`. Leave the decision to the HAL.
  The dynamic sensor HAL defaults to 1600 ms using
  `sensors_hal.dynamic_sensor_hal.op_timeout_ms`. Check the property
  service and ueventd logs with the product policy loaded. A property
  present in a file can still be rejected during boot.
- Keep both Peach board files and the regulatory database under
  `/odm/etc/wifi/peach`. CNSS2 selects the board file from the RF
  variant in the Hummer device tree. Check that the early modules
  supply `oplus_project` before the Wi-Fi driver is loaded.
- Keep the CNSS daemon and its data directories. The old ODM migration
  hook expects a different INI layout and can rewrite persistent files.
  The OEM SAR script depends on a framework extension and command tool
  absent here. Retain the vendor SAR configuration and verify the actual
  transmit power scenarios on hardware before radio acceptance.
- Keep the IPACM post-fs-data actions. They create the destination for
  the filter XML even when the optional diagnostics service is absent.
- Keep the phone class and Bluetooth profile switches in product.prop
  aligned with the stock phone and the AOSP phone defaults. Audio
  offload properties alone leave the A2DP source, AVRCP target and HFP
  gateway disabled. The OTA test checks the installed product image.
  Test calls, media, controls and peripheral input with real peers.
- Extract the two LE Audio JSON files together with their binary
  FlatBuffers schemas. The phone's codec table uses device_cnt, which
  the platform schema in this checkout does not accept. Each scenario
  needs a matching configuration. The HFP codec XML is supplied by
  the AOSP module and matches this stock release byte for byte.
  Apply the [Bluetooth audio patch](../patches/hardware_interfaces/)
  under `hardware/interfaces` if that tree still installs the two
  platform schemas unconditionally. The product flag in device.mk
  selects the vendor pair. Check for a single installer per file
  after changing either the platform or the blob list.
- Check both sensor configuration files against the assembled vendor
  namespace. The QSH and dynamic sensor sub-HALs need an exported
  MultiHAL entry point. Test ambient light events separately on hardware.
- The stock VP9 limits allow 2,211,840 blocks of 16 by 16 pixels per
  second. Both 4K performance points advertise 60 fps with a 120 fps
  peak at smaller frame sizes. Recheck the block budget and the stock
  XML before changing these points for another firmware version.

## Boot control and first-stage verification

On kernels with UFS BSG and no SCSI generic nodes, check whether the
Qualcomm boot HAL looks up a SCSI generic path before using BSG. If so,
apply the [BSG transport patch](../patches/hardware_qcom-caf_bootctrl/0001-independent-ufs-bsg.patch)
to `hardware/qcom-caf/bootctrl` and rebuild both the vendor and recovery
services. Check the selected slot again after a real reboot. Switching
from fastbootd to the recovery menu can keep the same running kernel.

The AVB root chains to boot, dtbo and recovery as well as vbmeta_system
and vbmeta_vendor. Keep the three raw devices in the first-stage fstab.
The emmc entries create the slot-specific nodes without mounting them.
The initial ramdisk needs the entries before ueventd starts. Test the
packed vendor ramdisk with `build/tests/check_ota.py`. Entering recovery
does not exercise normal first-stage mounts.

## Display policy

The Hummer composer uses two Binder registries. It connects to
`display.qservice` through `/dev/vndbinder` before it registers its AIDL
interfaces with the system service manager. Include the AOSP
`vndservicemanager` package and its init file. A running composer process
can still be waiting for the vendor registry.

The same composer process registers OPlus CWB through
`libcwb_qcom_aidl.so`. Assign this instance the protected SM8750
display configuration label. The generic OPlus service domain cannot
register it. Check the installed registry, labels and CWB version with
`build/tests/check_vendor.py`. On the phone, verify composer registration
and a working display separately.

Hummer supplies 120 Hz default and peak rates. Android controls the
minimum rate, content detection and touch timing. Check the final
`vendor/build.prop` and any product overrides after each vendor update.
The Android 17 defaults used here allow a 200 ms touch boost. A player
can temporarily select a higher rate during interaction. Measure the
physical mode and application frame rate separately, including in
battery saver.

The AA590 panel can report an internal display port other than zero.
Confirm the physical display ID and the selected configuration at
runtime before relying on `display_port_0.xml`. On the framework
fallback path, verify the brightness curve and timing with the active
overlays. Do not copy a calibration from a different panel.

If the global resource path in your Android 17 branch leaves all four
auto-brightness debounce fields at -1, apply the [framework change](../patches/frameworks_base/0001-global-auto-brightness-debounce.patch)
in `frameworks/base`. This affects primary displays using the global
fallback. The change reads the existing brightening and darkening
delays, lets idle mode inherit them when needed and leaves dedicated
display configurations intact. Run
`atest DisplayServiceTests:DisplayDeviceConfigTest` on a test system.
Check the selected configuration and transition times in
`dumpsys display`, including brief spikes and sustained changes in
both directions. Longer delays can slow the response outdoors.

The PKR110 Android 17 OTA specifies 4000 ms for brightening and
8000 ms for darkening, with a 250 ms sensor period. Its product
overlays leave those three defaults intact. These are framework
resources. OEM processing and sensor reporting can affect the actual
response.

Hummer advertises Android's managed natural color mode (0). An empty
mode list can hide the color controls in Settings. Check the active
overlay, color inversion and user switching after changing this list.
Before enabling boosted mode, check that switching to a user without
a saved mode does not carry over the previous user's saturation.
Vendor mode IDs require matching display support.

## Kernel and thermal choices

The Android build must pick up [kernel_73.mk](../build/tasks/kernel_73.mk).
The rule selects tools from the checked-out ACK and Android build, then
validates the distribution and [layout](../build/kernel_73.layout).
Source builds are the default. For a local cache set
`TARGET_KERNEL_DIST_CACHE` to an already verified dist directory. Clear
the variable for a source build. Review layout changes alongside vendor
ramdisk, recovery and DLKM module ordering. Use the same 7.3 build for
all of them. Stock 6.6 recovery modules are incompatible.

The Android target files depend on the kernel staging stamp. Regenerate
`SHA256SUMS` with the distribution whenever a module changes, including
updates that leave the kernel and device tree images untouched.
`build/tests/test_kernel_rules.py` checks both Kati paths. Compare the
actual target files against the new distribution before testing an OTA.

The default Android product uses `KERNEL_73_THERMAL_PROFILE=qcom` for the
SM8750 QCOM thermal HAL. Set `HUMMER_THERMAL_PROFILE=qcom` when preparing
a standalone dist for this product. The standalone kernel also has a
`board` profile. Verify the policy requested by the product before
switching profiles. The Health implementation expects Oplus charger v2
battery current in discharge-positive mA and exports charge-positive µA.
The gauge can register `battery` after the Health service starts. The
device specifies the supported paths in [HummerBattery.h](../health/HummerBattery.h)
and keeps the Android polling intervals in both normal and charger mode.
After a cold boot, check that `batteryPresent`, capacity and current agree
with sysfs on the first update after registration. Recheck the paths and
current units when changing the fuel gauge or power driver.

The battery and USB power supply are children of the Oplus MMS gauge and
wired topics. The [device labels](../sepolicy/vendor/genfs_contexts) use
the Sun supply types and keep each wakeup subtree separate. Check both
resolved paths when changing DT or switching charger drivers. The OTA
test checks the four labels in the packaged vendor policy.

Keep `charger_res_images_vendor` in the product when customizing the
charging animation. Vendor Health uses the default warning icon if
`animation.txt` omits `overheat` or cannot be parsed. The OTA check
looks for that icon and any explicit override on the vendor image.
The Android 17 default uses palette transparency. If minui still expands
the palette without stripping the extra alpha byte, apply the
[minui fix](../patches/bootable_recovery/0001-minui-keep-palette-rows-rgb.patch)
under `bootable/recovery`. Check the normal animation at 54.9 °C and the
warning icon at 55 °C with a simulated battery in a VM. Never heat a
real battery for this test.

On Android, check both the Thermal HAL and the vendor engine. When
`sys.boot_completed` becomes 1, `init_thermal-engine-v2.rc` resets
`vendor.thermal-engine.completed` to 0 and restarts the engine. Expect
the engine to publish 1 after initialization. The OTA check verifies
the exact boolean property label. A successful `IThermal` lookup alone
does not show whether the engine finished or whether either CPU cluster
has actually throttled.

## Optional AOSP IMS media trial

The default product does not install the AOSP IMS trial services. For an
isolated trial at `packages/modules/ImsMedia` revision `0101cb4caf48`,
the native table tries to register `setTestMode(I)V` on a class that has
no such method. ART aborts while loading `libimsmedia.so`. The
[optional patch](../patches/packages_modules_ImsMedia/0001-imsmedia-drop-obsolete-setTestMode-registration.patch)
removes the stale registration and its logging stub. It leaves the Binder
method on `ImsMediaController` intact.

Check the revision and the Java declarations before applying the patch
in a trial checkout. Skip it if upstream has reconciled the two tables.
After selecting the trial product, run these commands from the Android root.

```bash
umask 022
fix="$PWD/device/oneplus/hummer/patches/packages_modules_ImsMedia/0001-imsmedia-drop-obsolete-setTestMode-registration.patch"
git -C packages/modules/ImsMedia apply --check "$fix" &&
    git -C packages/modules/ImsMedia apply "$fix" &&
    m libimsmedia ImsMediaService
```

The matching APK and patched library registered all seven media methods
on arm64 ART. The vendor VINTF manifests do not declare the standard AOSP
`IRadioIms` endpoint expected by this trial. Keep the services out of the
product until a compatible provider and radio path have been validated.

## GSI framework compatibility

Run from the Android source root with the Android host tools built. Use
an unpacked Hummer target-files directory and a local raw Android 17 GSI
that bundles product and system_ext under system. The ext4 path extracts
only the selected metadata and APEX packages with debugfs. The EROFS path
uses fsck.erofs to extract the image, so allow enough temporary space.
The tool never mounts a disk or contacts a device. Each run requires a
new output directory.

```sh
umask 022
tool=device/oneplus/hummer/build/tests/check_gsi_vintf.py
python3 -B "$tool" "$gsi" "$target_files" out/gsi-original
```

Check the exit status and both SKU logs. A GSI can start init and reach
Binder while missing the 7.3 kernel rules or device HAL declarations.
To evaluate the existing Hummer and QCOM framework matrix sources in a
temporary copy, use a separate invocation.

```sh
umask 022
python3 -B "$tool" "$gsi" "$target_files" out/gsi-hummer --with-hummer
```

The second invocation writes `compatibility_matrix.hummer.xml` only if the
schema check and both default and sun checks pass. It tests the extra
framework matrix under `/system_ext/etc/vintf/` and leaves the GSI intact.
Both runs use the target's VENDOR, ODM, kernel release and kernel config,
and the framework and vendor APEX files. A device product inheriting the
Hummer BoardConfig already supplies these rules. Avoid including them
twice. A compatible result covers VINTF only. It does not establish that
hardware services work or that this system can boot on a phone.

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
python3 -B "$tests/check_vendor.py" "$ANDROID_PRODUCT_OUT"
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
