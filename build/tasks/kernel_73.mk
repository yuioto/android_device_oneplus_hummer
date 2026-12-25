#
# SPDX-FileCopyrightText: 2026 The Yukire Project
# SPDX-License-Identifier: Apache-2.0
#
# One-shot AOSP Strict GKI android18-7.3 (Rust Binder) + 32-stage OOT modules + DTB/DTBO task.
# Auto-included by AOSP build/make/core/Makefile via $(wildcard device/*/*/build/tasks/*.mk).
#
# Modes:
#   1. Default (clean GitHub / CI one-shot build):
#      Builds kernel/oneplus/sm8750 (0-diff ACK android18-7.3), kernel/oneplus/sm8750-modules,
#      and kernel/oneplus/sm8750-devicetrees via kernel/oneplus/sm8750-modules/build/build.sh
#      into $(TARGET_OUT_INTERMEDIATES)/KERNEL_73_BUILD/dist, then stages Image, dtb.img,
#      dtbo.img, system_dlkm, vendor_boot ramdisk, and vendor_dlkm modules.
#   2. Local cache mode (optional env var, never hardcoded in Git):
#      Export TARGET_KERNEL_DIST_CACHE=/abs/path/to/out/dist to skip rebuilding the kernel
#      and stage directly from cached dist artifacts using the exact same AOSP packaging rules.
#

ifeq ($(TARGET_DEVICE),hummer)

KERNEL_73_BUILD_ROOT := $(TARGET_OUT_INTERMEDIATES)/KERNEL_73_BUILD
KERNEL_73_BUILD_ROOT_ABS := $(abspath $(KERNEL_73_BUILD_ROOT))
KERNEL_73_DIST_DIR := $(KERNEL_73_BUILD_ROOT)/dist
KERNEL_73_STAMP := $(KERNEL_73_BUILD_ROOT)/kernel_73.stamp
KERNEL_73_BUILD_SCRIPT := $(abspath $(TARGET_KERNEL_MODULES_SOURCE)/build/build.sh)

# Auto-detect AOSP prebuilt toolchains for clean one-shot source builds
KERNEL_73_CLANG_DIR ?= $(abspath prebuilts/clang/host/linux-x86/clang-r596125)
KERNEL_73_RUST_BIN ?= $(abspath prebuilts/rust-toolchain/linux-x86/1.93.1/bin)
KERNEL_73_CLANG_TOOLS_BIN ?= $(abspath prebuilts/clang-tools/linux-x86/bin)
KERNEL_73_KBT_BIN ?= $(abspath prebuilts/kernel-build-tools/linux-x86/bin)
KERNEL_73_JOBS ?= $(shell getconf _NPROCESSORS_ONLN)
KBUILD_BUILD_USER ?= yuioto
KBUILD_BUILD_HOST ?= yukire

define stage-dlkm-partition
	@echo "Staging $(1) kernel modules from $(2) -> $(3)"
	$(hide) rm -rf $(3)/lib/modules && mkdir -p $(3)/lib/modules
	$(hide) cp -f $(2)/*.ko $(3)/lib/modules/
	$(hide) for meta in modules.load modules.dep modules.alias modules.softdep modules.blocklist modules.order; do \
		if [ -f "$(2)/$$meta" ]; then cp -f "$(2)/$$meta" "$(3)/lib/modules/$$meta"; fi; \
	done
	$(hide) if [ -n "$(4)" ]; then \
		mkdir -p $$(dirname "$(4)"); \
		for f in $(3)/lib/modules/*; do \
			echo "lib/modules/$$(basename "$$f")" >> "$(4)"; \
		done; \
		sort -u "$(4)" -o "$(4)"; \
	fi
endef

$(KERNEL_73_STAMP): $(system_dlkmimage_intermediates)/file_list.txt $(vendor_dlkmimage_intermediates)/file_list.txt
	$(hide) umask 022 && mkdir -p $(KERNEL_73_BUILD_ROOT)
ifneq ($(strip $(TARGET_KERNEL_DIST_CACHE)),)
	@echo "=== [hummer] Staging Strict GKI 7.3 kernel artifacts from local cache: $(TARGET_KERNEL_DIST_CACHE) ==="
	$(hide) if [ ! -f "$(TARGET_KERNEL_DIST_CACHE)/Image" ] || [ ! -f "$(TARGET_KERNEL_DIST_CACHE)/dtb.img" ]; then \
		echo "ERROR: TARGET_KERNEL_DIST_CACHE ($(TARGET_KERNEL_DIST_CACHE)) is missing Image or dtb.img" >&2; \
		exit 1; \
	fi
	$(hide) rm -rf $(KERNEL_73_DIST_DIR) && mkdir -p $(KERNEL_73_DIST_DIR)
	$(hide) cp -a $(TARGET_KERNEL_DIST_CACHE)/. $(KERNEL_73_DIST_DIR)/
else
	@echo "=== [hummer] Building Strict GKI android18-7.3 (Rust Binder) + 32-stage OOT modules + DTBs ==="
	$(hide) if [ ! -x "$(KERNEL_73_BUILD_SCRIPT)" ]; then \
		echo "ERROR: $(KERNEL_73_BUILD_SCRIPT) not found. Sync kernel/oneplus/sm8750* or set TARGET_KERNEL_DIST_CACHE." >&2; \
		exit 1; \
	fi
	$(hide) env \
		PATH="$(KERNEL_73_CLANG_DIR)/bin:$(KERNEL_73_RUST_BIN):$(KERNEL_73_CLANG_TOOLS_BIN):$$PATH" \
		CLANG_BIN="$(KERNEL_73_CLANG_DIR)/bin" \
		LIBCLANG_PATH="$(KERNEL_73_CLANG_DIR)/lib" \
		KSRC="$(abspath $(TARGET_KERNEL_SOURCE))" \
		MODS="$(abspath $(TARGET_KERNEL_MODULES_SOURCE))" \
		DT="$(abspath $(TARGET_KERNEL_DT_SOURCE))" \
		KOUT="$(KERNEL_73_BUILD_ROOT_ABS)/ack-7.3" \
		MOUT="$(KERNEL_73_BUILD_ROOT_ABS)/modules" \
		DTBOUT="$(KERNEL_73_BUILD_ROOT_ABS)/dtbs" \
		DIST="$(KERNEL_73_BUILD_ROOT_ABS)/dist" \
		KBT_BIN="$(KERNEL_73_KBT_BIN)" \
		KBUILD_BUILD_USER="$(KBUILD_BUILD_USER)" \
		KBUILD_BUILD_HOST="$(KBUILD_BUILD_HOST)" \
		$(if $(KERNEL_PREBUILTS_DIR),PREBUILTS="$(abspath $(KERNEL_PREBUILTS_DIR))",) \
		$(if $(KERNEL_CCACHE_DIR),CCACHE_DIR="$(abspath $(KERNEL_CCACHE_DIR))",) \
		JOBS="$(KERNEL_73_JOBS)" \
		bash "$(KERNEL_73_BUILD_SCRIPT)"
endif
	# Log ARM64 Image header runtime size (informational only; non-blocking)
	$(hide) python3 -c 'import struct, sys; b=open(sys.argv[1],"rb").read(32); sz=struct.unpack("<Q",b[16:24])[0]; print(f"[hummer] ARM64 Image image_size={sz/1048576:.2f} MiB")' "$(KERNEL_73_DIST_DIR)/Image"
	# Stage 3-partition GKI / OOT kernel module trees
	$(call stage-dlkm-partition,system_dlkm,$(KERNEL_73_DIST_DIR)/system_dlkm/lib/modules,$(TARGET_OUT_SYSTEM_DLKM),$(system_dlkmimage_intermediates)/file_list.txt)
	$(call stage-dlkm-partition,vendor_boot,$(KERNEL_73_DIST_DIR)/vendor_boot/lib/modules,$(TARGET_VENDOR_RAMDISK_OUT),)
	$(call stage-dlkm-partition,vendor_dlkm,$(KERNEL_73_DIST_DIR)/vendor_dlkm/lib/modules,$(TARGET_OUT_VENDOR_DLKM),$(vendor_dlkmimage_intermediates)/file_list.txt)
	$(hide) touch $@

$(INSTALLED_KERNEL_TARGET): $(KERNEL_73_STAMP)
	@echo "Installing Strict GKI 7.3 kernel: $@"
	$(hide) mkdir -p $(dir $@) && cp -f $(KERNEL_73_DIST_DIR)/Image $@

$(INSTALLED_DTBIMAGE_TARGET): $(KERNEL_73_STAMP)
	@echo "Installing SM8750 DTB image: $@"
	$(hide) mkdir -p $(dir $@) && cp -f $(KERNEL_73_DIST_DIR)/dtb.img $@

$(BOARD_PREBUILT_DTBOIMAGE): $(KERNEL_73_STAMP)
	@echo "Staging hummer DTBO image: $@"
	$(hide) touch -c $@

# Hook packaging targets so modules are staged before ramdisk / EROFS images are packed
$(INTERNAL_VENDOR_RAMDISK_TARGET): $(KERNEL_73_STAMP)
$(INSTALLED_SYSTEM_DLKMIMAGE_TARGET): $(KERNEL_73_STAMP)
$(INSTALLED_VENDOR_DLKMIMAGE_TARGET): $(KERNEL_73_STAMP)

.PHONY: kernel_73
kernel_73: $(INSTALLED_KERNEL_TARGET) $(INSTALLED_DTBIMAGE_TARGET) $(INSTALLED_DTBOIMAGE_TARGET)

endif # TARGET_DEVICE == hummer
