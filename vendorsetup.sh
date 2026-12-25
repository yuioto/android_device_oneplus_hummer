# Shebang is intentionally missing - sourced by build/envsetup.sh
#
# SPDX-FileCopyrightText: 2026 The Yukire Project
# SPDX-License-Identifier: Apache-2.0
#

# Default build identity (runs before vendor/yaap/vendorsetup.sh; caller env overrides)
[ -z "${BUILD_USERNAME}" ] && export BUILD_USERNAME=yuioto
[ -z "${BUILD_HOSTNAME}" ] && export BUILD_HOSTNAME=yukire
