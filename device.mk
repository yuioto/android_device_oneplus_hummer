#
# SPDX-FileCopyrightText: 2026 The Yukire Project
# SPDX-License-Identifier: Apache-2.0
#
# Clean-room Android 17 device configuration for OnePlus Ace 5 Pro (PKR110 / hummer)
#

DEVICE_PATH := device/oneplus/hummer

# Shipping API level (launched on Android 15 / API 35, GRF Vendor API 202404)
PRODUCT_SHIPPING_API_LEVEL := 35
PRODUCT_ENABLE_UFFD_GC := true

# Virtual A/B with LZ4 userspace snapshots (matching stock cow_version=3 / lz4)
PRODUCT_USE_DYNAMIC_PARTITIONS := true
$(call inherit-product, $(SRC_TARGET_DIR)/product/virtual_ab_ota/launch_with_vendor_ramdisk.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/virtual_ab_ota/vabc_features.mk)
PRODUCT_VIRTUAL_AB_COMPRESSION_METHOD := lz4
PRODUCT_VIRTUAL_AB_COW_VERSION := 3

# Enable project quotas and casefolding on userdata
$(call inherit-product, $(SRC_TARGET_DIR)/product/emulated_storage.mk)

# Generic updatable apex & mainline
$(call inherit-product, $(SRC_TARGET_DIR)/product/updatable_apex.mk)

# Dalvik heap configuration (12-16 GB RAM flagship)
$(call inherit-product, frameworks/native/build/phone-xhdpi-6144-dalvik-heap.mk)

# Use the Android 17 memory daemon with the stock 4 GiB LZ4 policy.
PRODUCT_SYSTEM_PROPERTIES += \
    mmd.zram.enabled=true \
    mmd.zram.size=4294967296 \
    mmd.zram.comp_algorithm=lz4 \
    mmd.zram.device_priority=32758 \
    mmd.zram.writeback.enabled=false

# Qualcomm common RFS symlinks, vendor linker config & CLO telephony extensions
$(call inherit-product, hardware/qcom-caf/common/common.mk)

# Soong namespaces
PRODUCT_SOONG_NAMESPACES += \
    $(DEVICE_PATH) \
    hardware/qcom-caf/bootctrl \
    hardware/qcom-caf/thermal \
    hardware/qcom-caf/wlan \
    vendor/qcom/opensource/power \
    vendor/qcom/opensource/usb

ifneq ($(wildcard hardware/oneplus),)
PRODUCT_SOONG_NAMESPACES += hardware/oneplus
PRODUCT_PACKAGES += \
    KeyHandler \
    tri-state-key-calibrate
endif

# Screen density (1264x2780 6.78" BOE X2 OLED, stock ro.sf.lcd_density=560)
PRODUCT_AAPT_CONFIG := normal
PRODUCT_AAPT_PREF_CONFIG := xxhdpi
PRODUCT_AAPT_PREBUILT_DPI := xxxhdpi xxhdpi xhdpi hdpi

# Boot animation
TARGET_BOOT_ANIMATION_RES := 1080

# A/B OTA updater & update engine
PRODUCT_PACKAGES += \
    checkpoint_gc \
    otapreopt_script \
    update_engine \
    update_engine_sideload \
    update_verifier

AB_OTA_POSTINSTALL_CONFIG += \
    RUN_POSTINSTALL_system=true \
    POSTINSTALL_PATH_system=system/bin/otapreopt_script \
    FILESYSTEM_TYPE_system=erofs \
    POSTINSTALL_OPTIONAL_system=true

AB_OTA_POSTINSTALL_CONFIG += \
    RUN_POSTINSTALL_vendor=true \
    POSTINSTALL_PATH_vendor=bin/checkpoint_gc \
    FILESYSTEM_TYPE_vendor=erofs \
    POSTINSTALL_OPTIONAL_vendor=true

# Prelinked audio modules checked by build/audio/Android.mk.
PRODUCT_PACKAGES += \
    android.hardware.bluetooth.audio_sw_hummer \
    libaudiobinauralrecord_hummer \
    libaudiocorehal.default_hummer \
    libaudiocorehal.qti_hummer \
    libaudioserviceexampleimpl_hummer \
    libvirtualaudio_hummer

# Match the vendor LE Audio configuration format.
$(call soong_config_set_bool,hardware_interfaces_bluetooth,use_vendor_le_audio_schemas,true)
PRODUCT_PACKAGES += hfp_codec_capabilities_xml

# QTI Composer registers display.qservice through /dev/vndbinder.
PRODUCT_PACKAGES += vndservicemanager

# Camera and display plug-ins.
PRODUCT_PACKAGES += \
    android.hardware.graphics.common-V5-ndk.vendor \
    vendor.qti.hardware.display.allocator@4.0.vendor

# Boot control (QTI AIDL)
PRODUCT_PACKAGES += \
    android.hardware.boot-service.qti \
    android.hardware.boot-service.qti.recovery

# Fastbootd
PRODUCT_PACKAGES += \
    fastbootd

# Health & Charger (AOSP AIDL)
PRODUCT_PACKAGES += \
    android.hardware.health-service.hummer \
    android.hardware.health-service.hummer_recovery \
    charger_res_images_vendor

# Power (QTI AIDL)
PRODUCT_PACKAGES += \
    android.hardware.power-service-qti

# Memtrack (QCOM CAF OSS AIDL)
PRODUCT_PACKAGES += \
    vendor.qti.hardware.memtrack-service

# Match the QTI and dynamic sub-HALs listed in vendor/etc/sensors/hals.conf.
PRODUCT_PACKAGES += \
    android.hardware.sensors-service.multihal \
    sensors.dynamic_sensor_hal

# Thermal (QCOM CAF AIDL)
PRODUCT_PACKAGES += \
    android.hardware.thermal-service.qti

# USB (QCOM AIDL)
PRODUCT_PACKAGES += \
    android.hardware.usb-service.qti \
    android.hardware.usb.gadget-service.qti

# Wi-Fi
PRODUCT_PACKAGES += \
    android.hardware.wifi-service \
    hostapd \
    wpa_supplicant \
    wpa_supplicant.conf

# DRM (Clearkey AIDL; Widevine extracted from stock vendor)
# Bluetooth Audio (QTI AIDL v4 offload) and Consumer IR are provided by stock vendor/odm blobs.
PRODUCT_PACKAGES += \
    android.hardware.drm-service.clearkey

# Media (AOSP software C2 codecs; QTI hardware C2 extracted from stock vendor)
PRODUCT_PACKAGES += \
    libcodec2_hidl@1.2 \
    libcodec2_vndk

# Rootdir (fstab & init scripts)
PRODUCT_PACKAGES += \
    fstab.qcom \
    fstab.qcom.ramdisk \
    hummer_system_dlkm_modprobe \
    hummer_vendor_modprobe \
    init.hummer.rc \
    ueventd.hummer.rc

# Qualcomm firmware mount points on the read-only vendor filesystem.
PRODUCT_PACKAGES += \
    vendor_bt_firmware_mountpoint \
    vendor_dsp_mountpoint \
    vendor_firmware_mnt_mountpoint

# qcacld uses a chip-specific request_firmware() name before the generic fallback.
PRODUCT_COPY_FILES += \
    vendor/oneplus/hummer/proprietary/vendor/etc/wifi/peach_v2/WCNSS_qcom_cfg.ini:$(TARGET_COPY_OUT_VENDOR)/firmware/wlan/qca_cld/peach_v2/WCNSS_qcom_cfg.ini

# Keylayout (Alert Slider AK09970) & DisplayDeviceConfig (BOE X2 AA590_P_3_A0020)
PRODUCT_COPY_FILES += \
    $(DEVICE_PATH)/configs/keylayout/oplus_ak09970.kl:$(TARGET_COPY_OUT_VENDOR)/usr/keylayout/oplus_ak09970.kl \
    $(DEVICE_PATH)/configs/display/display_port_0.xml:$(TARGET_COPY_OUT_VENDOR)/etc/displayconfig/display_port_0.xml \
    $(DEVICE_PATH)/configs/display/display_id_4630946685746860179.xml:$(TARGET_COPY_OUT_VENDOR)/etc/displayconfig/display_id_4630946685746860179.xml \
    $(DEVICE_PATH)/configs/display/display_port_147.xml:$(TARGET_COPY_OUT_VENDOR)/etc/displayconfig/display_port_147.xml

# Overlays (RROs grounded in stock ColorOS 17 PKR110 display/power/UI metrics)
PRODUCT_PACKAGES += \
    FrameworksResHummer \
    SystemUIResHummer \
    WifiResHummer

# Hardware feature permissions (verified from stock vendor/odm/my_product permissions)
PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.audio.low_latency.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.audio.low_latency.xml \
    frameworks/native/data/etc/android.hardware.audio.pro.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.audio.pro.xml \
    frameworks/native/data/etc/android.hardware.bluetooth.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth.xml \
    frameworks/native/data/etc/android.hardware.bluetooth_le.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth_le.xml \
    frameworks/native/data/etc/android.hardware.camera.concurrent.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.concurrent.xml \
    frameworks/native/data/etc/android.hardware.camera.flash-autofocus.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.flash-autofocus.xml \
    frameworks/native/data/etc/android.hardware.camera.front.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.front.xml \
    frameworks/native/data/etc/android.hardware.camera.full.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.full.xml \
    frameworks/native/data/etc/android.hardware.camera.raw.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.raw.xml \
    frameworks/native/data/etc/android.hardware.consumerir.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.consumerir.xml \
    frameworks/native/data/etc/android.hardware.fingerprint.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.fingerprint.xml \
    frameworks/native/data/etc/android.hardware.location.gps.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.location.gps.xml \
    frameworks/native/data/etc/android.hardware.nfc.ese.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.ese.xml \
    frameworks/native/data/etc/android.hardware.nfc.hce.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.hce.xml \
    frameworks/native/data/etc/android.hardware.nfc.hcef.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.hcef.xml \
    frameworks/native/data/etc/android.hardware.nfc.uicc.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.uicc.xml \
    frameworks/native/data/etc/android.hardware.nfc.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.xml \
    frameworks/native/data/etc/android.hardware.opengles.aep.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.opengles.aep.xml \
    frameworks/native/data/etc/android.hardware.se.omapi.ese.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.se.omapi.ese.xml \
    frameworks/native/data/etc/android.hardware.se.omapi.uicc.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.se.omapi.uicc.xml \
    frameworks/native/data/etc/android.hardware.sensor.accelerometer.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.accelerometer.xml \
    frameworks/native/data/etc/android.hardware.sensor.compass.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.compass.xml \
    frameworks/native/data/etc/android.hardware.sensor.gyroscope.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.gyroscope.xml \
    frameworks/native/data/etc/android.hardware.sensor.hifi_sensors.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.hifi_sensors.xml \
    frameworks/native/data/etc/android.hardware.sensor.light.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.light.xml \
    frameworks/native/data/etc/android.hardware.sensor.proximity.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.proximity.xml \
    frameworks/native/data/etc/android.hardware.sensor.stepcounter.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.stepcounter.xml \
    frameworks/native/data/etc/android.hardware.sensor.stepdetector.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.stepdetector.xml \
    frameworks/native/data/etc/android.hardware.telephony.cdma.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.telephony.cdma.xml \
    frameworks/native/data/etc/android.hardware.telephony.gsm.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.telephony.gsm.xml \
    frameworks/native/data/etc/android.hardware.touchscreen.multitouch.jazzhand.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.touchscreen.multitouch.jazzhand.xml \
    frameworks/native/data/etc/android.hardware.usb.accessory.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.usb.accessory.xml \
    frameworks/native/data/etc/android.hardware.usb.host.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.usb.host.xml \
    frameworks/native/data/etc/android.hardware.vulkan.compute-0.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.vulkan.compute-0.xml \
    frameworks/native/data/etc/android.hardware.vulkan.level-1.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.vulkan.level-1.xml \
    frameworks/native/data/etc/android.hardware.vulkan.version-1_3.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.vulkan.version-1_3.xml \
    frameworks/native/data/etc/android.hardware.wifi.aware.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.aware.xml \
    frameworks/native/data/etc/android.hardware.wifi.direct.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.direct.xml \
    frameworks/native/data/etc/android.hardware.wifi.passpoint.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.passpoint.xml \
    frameworks/native/data/etc/android.hardware.wifi.rtt.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.rtt.xml \
    frameworks/native/data/etc/android.hardware.wifi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.xml \
    frameworks/native/data/etc/android.software.device_id_attestation.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.device_id_attestation.xml \
    frameworks/native/data/etc/android.software.ipsec_tunnels.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.ipsec_tunnels.xml \
    frameworks/native/data/etc/android.software.midi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.midi.xml \
    frameworks/native/data/etc/android.software.opengles.deqp.level-2024-03-01.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.opengles.deqp.level.xml \
    frameworks/native/data/etc/android.software.sip.voip.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.sip.voip.xml \
    frameworks/native/data/etc/android.software.verified_boot.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.verified_boot.xml \
    frameworks/native/data/etc/android.software.vulkan.deqp.level-2024-03-01.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.software.vulkan.deqp.level.xml \
    frameworks/native/data/etc/handheld_core_hardware.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/handheld_core_hardware.xml

# Inherit proprietary vendor blobs (generated via extract-files.py from stock ColorOS 17 OTA)
$(call inherit-product-if-exists, vendor/oneplus/hummer/hummer-vendor.mk)
