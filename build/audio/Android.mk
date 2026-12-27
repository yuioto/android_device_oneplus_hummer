# SPDX-License-Identifier: Apache-2.0
# Prelinked AudioReach binaries have fixed, mixed AIDL dependencies.
# Use BUILD_PREBUILT to check their actual ELF imports without compiling AIDL.
LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_DEVICE),hummer)

include $(CLEAR_VARS)
LOCAL_MODULE_STEM := libaudioserviceexampleimpl_hummer
LOCAL_VENDOR_MODULE := true
LOCAL_SHARED_LIBRARIES := \
    android.hardware.audio.core.sounddose-V2-ndk \
    android.hardware.bluetooth.audio-V4-ndk \
    android.hardware.bluetooth.audio-impl_hummer \
    android.hardware.common-V2-ndk \
    android.hardware.common.fmq-V1-ndk \
    android.media.audio.common.types-V4-ndk \
    libalsautilsv2 \
    libaudio_aidl_conversion_common_ndk \
    libaudioaidlcommon \
    libaudioutils_hummer \
    libbluetooth_audio_session_aidl_hummer \
    libmedia_helper \
    libmediautils_vendor \
    libnbaio_mono \
    libstagefright_foundation \
    libtinyalsav2 \
    libxml2 \
    qti-audio-types-aidl-V1-ndk
include $(LOCAL_PATH)/prebuilt.mk

include $(CLEAR_VARS)
LOCAL_MODULE_STEM := libaudiocorehal.qti
LOCAL_VENDOR_MODULE := true
LOCAL_MODULE_RELATIVE_PATH := hw
LOCAL_SHARED_LIBRARIES := \
    android.hardware.audio.common-V1-ndk \
    android.hardware.audio.core.sounddose-V1-ndk \
    android.hardware.audio.effect-V2-ndk \
    android.hardware.common-V2-ndk \
    android.media.audio.common.types-V3-ndk \
    libar-pal \
    libaudio_aidl_conversion_common_ndk \
    libaudioplatformconverter.qti \
    libaudioserviceexampleimpl_hummer \
    libaudioutils_hummer \
    libdiag \
    libexpat \
    libhardware \
    libhidlbase \
    libmedia_helper \
    libmediautils_vendor \
    libmemunreachable \
    libstagefright_foundation \
    libxml2 \
    qti-audio-types-aidl-V1-ndk
include $(LOCAL_PATH)/prebuilt.mk

include $(CLEAR_VARS)
LOCAL_MODULE_STEM := libaudiocorehal.default
LOCAL_VENDOR_MODULE := true
LOCAL_MODULE_RELATIVE_PATH := hw
LOCAL_SHARED_LIBRARIES := \
    android.hardware.common-V2-ndk \
    android.media.audio.common.types-V3-ndk \
    libaudioaidlcommon \
    libaudioserviceexampleimpl_hummer \
    libaudioutils_hummer \
    libhardware \
    libhidlbase \
    libmedia_helper \
    libstagefright_foundation \
    libxml2
include $(LOCAL_PATH)/prebuilt.mk

include $(CLEAR_VARS)
LOCAL_MODULE_STEM := android.hardware.bluetooth.audio_sw
LOCAL_VENDOR_MODULE := true
LOCAL_MODULE_RELATIVE_PATH := hw
LOCAL_SHARED_LIBRARIES := \
    android.hardware.bluetooth.audio-V4-ndk \
    android.hardware.bluetooth.audio-impl-qti \
    android.media.audio.common.types-V4-ndk \
    libaudioaidlcommon \
    libaudioserviceexampleimpl_hummer \
    libaudioutils_hummer \
    libbluetooth_audio_session_aidl_qti \
    libbluetooth_audio_session_qti \
    libhidlbase
include $(LOCAL_PATH)/prebuilt.mk

include $(CLEAR_VARS)
LOCAL_MODULE_STEM := libaudiobinauralrecord
LOCAL_ODM_MODULE := true
LOCAL_SHARED_LIBRARIES := \
    android.hardware.common-V2-ndk \
    android.media.audio.common.types-V3-ndk \
    libaudio_aidl_conversion_common_ndk \
    libaudioaidlcommon \
    libaudioserviceexampleimpl_hummer \
    libaudioutils_hummer \
    libhardware \
    qti-audio-types-aidl-V1-ndk
include $(LOCAL_PATH)/prebuilt.mk

include $(CLEAR_VARS)
LOCAL_MODULE_STEM := libvirtualaudio
LOCAL_ODM_MODULE := true
LOCAL_MODULE_RELATIVE_PATH := hw
LOCAL_SHARED_LIBRARIES := \
    android.hardware.common-V2-ndk \
    android.hardware.common.fmq-V1-ndk \
    android.media.audio.common.types-V3-ndk \
    libaudio_aidl_conversion_common_ndk \
    libaudioaidlcommon \
    libaudioserviceexampleimpl_hummer \
    libaudioutils_hummer \
    libmedia_helper \
    libmediautils_vendor \
    libnbaio_mono \
    libstagefright_foundation \
    libxml2 \
    qti-audio-types-aidl-V1-ndk \
    vendor.oplus.hardware.virtual_device.audio-V1-ndk \
    vendor.oplus.hardware.virtual_device.audio-impl
include $(LOCAL_PATH)/prebuilt.mk

endif
