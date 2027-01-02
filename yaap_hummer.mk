#
# SPDX-FileCopyrightText: 2026 The Yukire Project
# SPDX-License-Identifier: Apache-2.0
#

# Inherit 64-bit-only AOSP core and full telephony base (SM8750 Oryon has no AArch32)
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit_only.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base_telephony.mk)

# Inherit device configuration and QTI IMS capability declarations
$(call inherit-product, device/oneplus/hummer/device.mk)
$(call inherit-product, device/oneplus/hummer/ims.mk)

# Inherit common YAAP configuration
$(call inherit-product, vendor/yaap/config/common_full_phone.mk)

# Device identifiers
PRODUCT_NAME := yaap_hummer
PRODUCT_DEVICE := hummer
PRODUCT_MANUFACTURER := OnePlus
PRODUCT_BRAND := OnePlus
PRODUCT_MODEL := PKR110

PRODUCT_GMS_CLIENTID_BASE := android-oneplus

# YAAP build flags
TARGET_VENDOR_DEVICE_NAME := PKR110
TARGET_ENABLE_BLUR := true
TARGET_SUPPORTS_64_BIT_APPS := true

# YAAP About screen, Aperture camera, QTI IMS binding, and AIDL audio vendor extension
PRODUCT_PACKAGES += \
    ApertureOverlayHummer \
    SettingsResHummer \
    TelephonyResHummer \
    qtiaudiohalvendorextn

PRODUCT_SYSTEM_EXT_PROPERTIES += \
    ro.audio.ihaladaptervendorextension_enabled=true

# Stock ColorOS 17 (PKR110_17.0.0.101 CN01) fingerprint alignment
PRODUCT_BUILD_PROP_OVERRIDES += \
    BuildDesc="PKR110-user 17 AP3A.240617.008 V.33b0c14-cf643a-d39add release-keys" \
    BuildFingerprint=OnePlus/PKR110/OP60EBL1:17/AP3A.240617.008/V.33b0c14-cf643a-d39add:user/release-keys \
    DeviceName=OP60EBL1 \
    DeviceProduct=PKR110 \
    SystemDevice=OP60EBL1 \
    SystemName=PKR110
