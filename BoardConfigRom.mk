# SPDX-License-Identifier: Apache-2.0
# Only YAAP defines turbo_adapter in the system_ext public policy.
SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/rom

# YAAP reads the Oplus gauge in mA for the lock screen charging rate.
TARGET_CHARGE_RATE_MULTIPLIER := 1000
