# SPDX-License-Identifier: Apache-2.0

LOCAL_MODULE := $(patsubst %_hummer,%,$(LOCAL_MODULE_STEM))_hummer
LOCAL_MODULE_CLASS := SHARED_LIBRARIES
LOCAL_MODULE_SUFFIX := .so
LOCAL_MODULE_OWNER := oneplus
LOCAL_MULTILIB := 64
LOCAL_STRIP_MODULE := false
LOCAL_CHECK_ELF_FILES := true
LOCAL_PREBUILT_MODULE_FILE := vendor/oneplus/hummer/proprietary/$(if $(filter true,$(LOCAL_ODM_MODULE)),odm,vendor)/lib64/$(if $(LOCAL_MODULE_RELATIVE_PATH),$(LOCAL_MODULE_RELATIVE_PATH)/)$(LOCAL_MODULE_STEM).so
LOCAL_SHARED_LIBRARIES += \
    android.hardware.audio.core-V2-ndk \
    libbase \
    libbinder_ndk \
    libc++ \
    libcutils \
    libfmq \
    liblog \
    libutils
include $(BUILD_PREBUILT)
