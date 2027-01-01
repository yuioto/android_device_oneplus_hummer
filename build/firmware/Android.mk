# SPDX-License-Identifier: Apache-2.0
ifeq ($(TARGET_DEVICE),hummer)
ifeq ($(filter abl,$(AB_OTA_PARTITIONS)),abl)
ifneq ($(HUMMER_INCLUDE_STOCK_ABL),true)
$(error Unexpected ABL in the hummer OTA partition list)
endif
LOCAL_PATH := vendor/oneplus/hummer
ifneq ($(word 1,$(shell sha256sum $(LOCAL_PATH)/radio/abl.img)),a20904c9969cf1adb4c8dd06acceff90f4d3ba249209914c273540d457146d26)
$(error Expected the original PKR110 17.0.0.101 CN01 abl.img)
endif
$(call add-radio-file,radio/abl.img)
endif
endif
