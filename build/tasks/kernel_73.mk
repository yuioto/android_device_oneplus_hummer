#
# SPDX-FileCopyrightText: 2026 The Yukire Project
# SPDX-License-Identifier: Apache-2.0
#
# Hummer one-shot ACK 7.3 kernel build. Cache mode shares the same packaging gates.

ifeq ($(TARGET_DEVICE),hummer)

KERNEL_73_BUILD_ROOT := $(TARGET_OUT_INTERMEDIATES)/KERNEL_73_BUILD
KERNEL_73_BUILD_ROOT_ABS := $(abspath $(KERNEL_73_BUILD_ROOT))
KERNEL_73_DIST_DIR := $(KERNEL_73_BUILD_ROOT)/dist
KERNEL_73_STAMP := $(KERNEL_73_BUILD_ROOT)/kernel_73.stamp
KERNEL_73_BUILD_SCRIPT := $(TARGET_KERNEL_MODULES_SOURCE)/build/build.sh
KERNEL_73_DEVICE_DIR ?= device/oneplus/hummer
KERNEL_73_STAGE := $(KERNEL_73_DEVICE_DIR)/build/stage_kernel.py
KERNEL_73_LAYOUT := $(KERNEL_73_DEVICE_DIR)/build/kernel_73.layout
KERNEL_73_FILES := $(file <$(KERNEL_73_LAYOUT))

# Track the compiler specified by this ACK checkout. Android release trees can
# ship an older Rust toolchain, exposed through their stable rustfmt symlink.
KERNEL_73_CONSTANTS := $(TARGET_KERNEL_SOURCE)/bazel/constants.scl
# Kati only supports file reads while parsing, before recipe expansion.
KERNEL_73_CONSTANT_VALUES := $(file <$(KERNEL_73_CONSTANTS))
kernel-73-version = $(subst ",,$(patsubst $(1)=%,%,$(filter $(1)=%,$(KERNEL_73_CONSTANT_VALUES))))
KERNEL_73_CLANG_DIR ?= $(abspath prebuilts/clang/host/linux-x86/clang-$(call kernel-73-version,CLANG_VERSION))
KERNEL_73_RUST_ROOT := $(abspath $(or $(RUST_PREBUILTS_BASE),prebuilts/rust-toolchain)/linux-x86)
KERNEL_73_ACK_RUST := $(KERNEL_73_RUST_ROOT)/$(call kernel-73-version,RUSTC_VERSION)/bin
KERNEL_73_RUST_BIN ?= $(if $(RUST_PREBUILTS_VERSION),$(KERNEL_73_RUST_ROOT)/$(RUST_PREBUILTS_VERSION)/bin,\
    $(if $(wildcard $(KERNEL_73_ACK_RUST)/rustc),$(KERNEL_73_ACK_RUST),\
        $(patsubst %/,%,$(dir $(realpath $(KERNEL_73_RUST_ROOT)/stable/rustfmt)))))
KERNEL_73_RUST_BIN := $(strip $(KERNEL_73_RUST_BIN))
KERNEL_73_KBT_BIN ?= $(abspath prebuilts/kernel-build-tools/linux-x86/bin)
KERNEL_73_VENDOR_DTC ?= $(KERNEL_73_KBT_BIN)/dtc
KERNEL_73_HOST_BIN := $(abspath prebuilts/build-tools/linux-x86/bin)
KERNEL_73_PERL_BIN ?= $(patsubst %/perl,%,$(firstword $(wildcard \
    $(KERNEL_73_HOST_BIN)/perl $(KERNEL_73_KBT_BIN)/perl \
    $(abspath prebuilts/tools-lineage/linux-x86/bin/perl))))
KERNEL_73_PERL5LIB ?= $(wildcard $(abspath $(KERNEL_73_PERL_BIN)/../../common/perl-base))
KERNEL_73_OPENSSL ?= prebuilts/build-tools/linux-x86/bin/openssl
# Match android.hardware.thermal-service.qti selected by device.mk.
KERNEL_73_THERMAL_PROFILE ?= qcom
KERNEL_73_JOBS ?= 5
KBUILD_BUILD_USER ?= yuioto
KBUILD_BUILD_HOST ?= yukire

kernel-73-files = $(patsubst $(1)/%,%,$(filter $(1)/%,$(KERNEL_73_FILES)))
KERNEL_73_SYSTEM_FILES := $(call kernel-73-files,system_dlkm)
KERNEL_73_VENDOR_FILES := $(call kernel-73-files,vendor_dlkm)
KERNEL_73_BOOT_FILES := $(call kernel-73-files,vendor_boot)
KERNEL_73_INSTALLED := \
    $(addprefix $(TARGET_OUT_SYSTEM_DLKM)/,$(KERNEL_73_SYSTEM_FILES)) \
    $(addprefix $(TARGET_OUT_VENDOR_DLKM)/,$(KERNEL_73_VENDOR_FILES)) \
    $(addprefix $(TARGET_VENDOR_RAMDISK_OUT)/,$(KERNEL_73_BOOT_FILES))

# Let AOSP own the partition lists. Never append to another Ninja edge's outputs.
$(system_dlkmimage_intermediates)/file_list.txt: PRIVATE_FILES += $(KERNEL_73_SYSTEM_FILES)
$(vendor_dlkmimage_intermediates)/file_list.txt: PRIVATE_FILES += $(KERNEL_73_VENDOR_FILES)
$(vendor_ramdisk_intermediates)/file_list.txt: PRIVATE_FILES += $(KERNEL_73_BOOT_FILES)
$(system_dlkmimage_intermediates)/file_list.txt $(vendor_dlkmimage_intermediates)/file_list.txt \
    $(vendor_ramdisk_intermediates)/file_list.txt: $(KERNEL_73_LAYOUT)

# Kati looks up restat on the output that first reaches this edge.
KERNEL_73_OUTPUTS := $(KERNEL_73_INSTALLED) \
    $(KERNEL_73_DIST_DIR)/Image $(KERNEL_73_DIST_DIR)/dtb.img $(BOARD_PREBUILT_DTBOIMAGE) \
    $(KERNEL_73_DIST_DIR)/SHA256SUMS $(KERNEL_73_DIST_DIR)/kernel.release
.KATI_RESTAT: $(KERNEL_73_STAMP) $(KERNEL_73_OUTPUTS)
$(KERNEL_73_STAMP): .KATI_IMPLICIT_OUTPUTS := $(KERNEL_73_OUTPUTS)
$(KERNEL_73_STAMP): .KATI_DEPFILE := $(KERNEL_73_STAMP).d
$(KERNEL_73_STAMP): $(KERNEL_73_STAGE) $(dir $(KERNEL_73_STAGE))boot_modules.py $(KERNEL_73_LAYOUT) $(KERNEL_73_OPENSSL) \
    $(addprefix $(TARGET_KERNEL_MODULES_SOURCE)/build/,pack_dist.py verify_dist.py verify_hummer_dtb.py gki_signing.py) \
    $(addprefix $(HOST_OUT_EXECUTABLES)/,fdtoverlay fdtget)

ifneq ($(strip $(TARGET_KERNEL_DIST_CACHE)),)
$(KERNEL_73_STAMP): $(TARGET_KERNEL_DIST_CACHE)/SHA256SUMS
else
ifeq ($(strip $(KERNEL_73_PERL_BIN)),)
$(error Set KERNEL_73_PERL_BIN to the directory containing the Android build Perl)
endif
KERNEL_73_TOOLS := $(addprefix $(HOST_OUT_EXECUTABLES)/,bindgen fdtoverlaymerge fdtput)
$(KERNEL_73_STAMP): $(KERNEL_73_BUILD_SCRIPT) $(KERNEL_73_CONSTANTS) $(KERNEL_73_TOOLS) $(KERNEL_73_VENDOR_DTC) \
    $(KERNEL_73_KBT_BIN)/mkdtboimg $(KERNEL_73_KBT_BIN)/depmod \
    $(addprefix $(KERNEL_73_HOST_BIN)/,make flex bison m4) $(KERNEL_73_PERL_BIN)/perl \
    $(KERNEL_73_CLANG_DIR)/bin/clang $(KERNEL_73_RUST_BIN)/rustc
endif

$(KERNEL_73_STAMP):
	$(hide) umask 022 && mkdir -p "$(KERNEL_73_BUILD_ROOT)"
ifeq ($(strip $(TARGET_KERNEL_DIST_CACHE)),)
	@echo "=== [hummer] Building ACK 7.3, OOT drivers and device trees ==="
	$(hide) umask 022 && env \
		PATH="$(KERNEL_73_CLANG_DIR)/bin:$(KERNEL_73_RUST_BIN):$(KERNEL_73_PERL_BIN):$(KERNEL_73_HOST_BIN):$(KERNEL_73_KBT_BIN):$$PATH" \
		BISON_PKGDATADIR="$(abspath prebuilts/build-tools/common/bison)" \
		PERL5LIB="$(KERNEL_73_PERL5LIB)" \
		ROOT="$(abspath .)" PREBUILTS="$(abspath prebuilts)" \
		CLANG_BIN="$(KERNEL_73_CLANG_DIR)/bin" LIBCLANG_PATH="$(KERNEL_73_CLANG_DIR)/lib" \
		RUST_BIN="$(KERNEL_73_RUST_BIN)" \
		BINDGEN="$(abspath $(HOST_OUT_EXECUTABLES)/bindgen)" \
		KSRC="$(abspath $(TARGET_KERNEL_SOURCE))" MODS="$(abspath $(TARGET_KERNEL_MODULES_SOURCE))" \
		DT="$(abspath $(TARGET_KERNEL_DT_SOURCE))" KOUT="$(KERNEL_73_BUILD_ROOT_ABS)/ack-7.3" \
		MOUT="$(KERNEL_73_BUILD_ROOT_ABS)/modules" DTBOUT="$(KERNEL_73_BUILD_ROOT_ABS)/dtbs" \
		DIST="$(abspath $(KERNEL_73_DIST_DIR))" KBT_BIN="$(KERNEL_73_KBT_BIN)" \
		VENDOR_DTC="$(abspath $(KERNEL_73_VENDOR_DTC))" HUMMER_THERMAL_PROFILE="$(KERNEL_73_THERMAL_PROFILE)" \
		FDTGET="$(abspath $(HOST_OUT_EXECUTABLES)/fdtget)" FDTPUT="$(abspath $(HOST_OUT_EXECUTABLES)/fdtput)" \
		FDTOVERLAY="$(abspath $(HOST_OUT_EXECUTABLES)/fdtoverlay)" \
		FDTOVERLAYMERGE="$(abspath $(HOST_OUT_EXECUTABLES)/fdtoverlaymerge)" \
		MKDTBOIMG="$(KERNEL_73_KBT_BIN)/mkdtboimg" DEPMOD="$(KERNEL_73_KBT_BIN)/depmod" \
		KERNEL_OPENSSL="$(abspath $(KERNEL_73_OPENSSL))" \
		KBUILD_BUILD_USER="$(KBUILD_BUILD_USER)" KBUILD_BUILD_HOST="$(KBUILD_BUILD_HOST)" \
		PYTHONDONTWRITEBYTECODE=1 USE_CCACHE=0 JOBS="$(KERNEL_73_JOBS)" \
		bash "$(KERNEL_73_BUILD_SCRIPT)" --all
endif
	$(hide) umask 022 && KERNEL_OPENSSL="$(abspath $(KERNEL_73_OPENSSL))" python3 -B "$(KERNEL_73_STAGE)" \
		$(if $(strip $(TARGET_KERNEL_DIST_CACHE)),--cache "$(TARGET_KERNEL_DIST_CACHE)",) \
		--thermal-profile "$(KERNEL_73_THERMAL_PROFILE)" \
		--fdtget "$(abspath $(HOST_OUT_EXECUTABLES)/fdtget)" \
		--fdtoverlay "$(abspath $(HOST_OUT_EXECUTABLES)/fdtoverlay)" \
		--dist "$(KERNEL_73_DIST_DIR)" --core "$(TARGET_KERNEL_SOURCE)" \
		--modules "$(TARGET_KERNEL_MODULES_SOURCE)" --dt "$(TARGET_KERNEL_DT_SOURCE)" \
		--system "$(TARGET_OUT_SYSTEM_DLKM)" --vendor "$(TARGET_OUT_VENDOR_DLKM)" \
		--ramdisk "$(TARGET_VENDOR_RAMDISK_OUT)" --stamp "$@" --depfile "$@.d"

$(INSTALLED_KERNEL_TARGET): $(KERNEL_73_DIST_DIR)/Image
	$(hide) umask 022 && mkdir -p $(dir $@) && cp -f $< $@

$(INSTALLED_DTBIMAGE_TARGET): $(KERNEL_73_DIST_DIR)/dtb.img
	$(hide) umask 022 && mkdir -p $(dir $@) && cp -f $< $@

$(INTERNAL_VENDOR_RAMDISK_TARGET): $(KERNEL_73_STAMP)
$(INSTALLED_FILES_FILE_SYSTEM_DLKM) $(INSTALLED_FILES_FILE_VENDOR_DLKM): $(KERNEL_73_STAMP)
$(INSTALLED_SYSTEM_DLKMIMAGE_TARGET) $(INSTALLED_VENDOR_DLKMIMAGE_TARGET): $(KERNEL_73_STAMP)
$(system_dlkmimage_intermediates)/staging_dir.stamp $(vendor_dlkmimage_intermediates)/staging_dir.stamp: $(KERNEL_73_STAMP)

# target_files copies the module trees even when the kernel and DT timestamps are unchanged.
ifdef BUILT_TARGET_FILES_DIR
$(BUILT_TARGET_FILES_DIR): $(KERNEL_73_STAMP)
endif

.PHONY: kernel_73
kernel_73: $(KERNEL_73_STAMP) $(INSTALLED_KERNEL_TARGET) $(INSTALLED_DTBIMAGE_TARGET) $(INSTALLED_DTBOIMAGE_TARGET)

endif
